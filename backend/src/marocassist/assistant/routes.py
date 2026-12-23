"""HTTP routes of the assistant (Phase 4; architecture report section 5.5).

Every route is tenant-scoped (`/v1/tenants/{tenant_id}/assistant/...`):
SaaS-OS `require_permission` does authentication, tenant resolution (member
or the same 404), the per-tenant rate limit and RBAC. User sessions only: no
route accepts API keys in Phase 4. Turning AI on and off is the existing
consent route (`PUT /v1/tenants/{tenant_id}/consents/ai_assistant`), which
calls `assistant.consent`; no route here accepts AI settings input.

Conversations (list, read with messages and citations, create, rename,
delete one, delete all) and questions (`POST .../messages`, which runs
`assistant.service.ask`). A question needs an `Idempotency-Key`; a repeat
with the same key returns the stored answer without a second model call.
Questions have a product rate limit per tenant (`assistant_per_minute`,
`assistant_per_day`) with SaaS-OS's limiter, failing closed.

Errors carry a fixed code as `detail` (the web app translates it), a
`Retry-After` header when there is one and the SaaS-OS request id as
`X-AI-Request-ID` for support. Titles are redacted like questions.
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field
from saas_os.api.context import RequestContext, RequestPrincipal
from saas_os.api.dependencies import require_permission
from saas_os.api.errors import service_unavailable
from saas_os.core.rbac import AuthorityNotAuthorizedError
from saas_os.infra.ratelimit import (
    RateLimitBackendError,
    RateLimitExceededError,
    enforce_rate_limit,
    get_ratelimit_config,
)

from marocassist.accounts.workspace_settings import read_locale
from marocassist.assistant import service, store
from marocassist.assistant.consent import ai_status
from marocassist.assistant.errors import AssistantError
from marocassist.assistant.gateway import Gateway, SaasOsGateway
from marocassist.assistant.redact import redact
from marocassist.config import get_settings
from marocassist.permissions import ASSISTANT, READ, USE

router = APIRouter(prefix="/v1/tenants/{tenant_id}/assistant", tags=["assistant"])

_read = require_permission(ASSISTANT, READ)
_use = require_permission(ASSISTANT, USE)

Lang = Literal["nl", "fr", "ar", "en"]
_LIMITER_FAILURE_RETRY_AFTER = 5


class AIStatusOut(BaseModel):
    """`state`: `on` (consent current and policy on), `off`,
    `consent_outdated` (an older consent text was accepted; the new one must
    be accepted again) or `unavailable` (the deployment offers no AI)."""

    state: Literal["on", "off", "consent_outdated", "unavailable"]
    consent_granted: bool
    consent_version: str


def _user_only(context: RequestContext) -> RequestContext:
    if context.principal is not RequestPrincipal.USER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")
    return context


def _reader(context: RequestContext = Depends(_read)) -> RequestContext:
    return _user_only(context)


def _user(context: RequestContext = Depends(_use)) -> RequestContext:
    return _user_only(context)


@router.get("/ai/status", response_model=AIStatusOut)
def get_ai_status(context: RequestContext = Depends(_reader)) -> AIStatusOut:
    try:
        current = ai_status(context.actor_id, context.tenant_id)
    except AuthorityNotAuthorizedError as exc:
        # Grant migration 0003 not applied to this tenant yet.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="ai_not_permitted"
        ) from exc
    return AIStatusOut(
        state=current.state,
        consent_granted=current.consent_granted,
        consent_version=current.consent_version,
    )


# --- Conversations and messages (work package F) --------------------------------------


class ConversationOut(BaseModel):
    conversation_id: uuid.UUID
    title: str
    lang: Lang
    created_at: datetime
    last_activity_at: datetime


class CitationOut(BaseModel):
    label: str
    item_id: str | None
    fact_id: str | None
    source_id: str | None


class MessageOut(BaseModel):
    """`status` is set on answers only: `answered`, `fallback` (blocked by
    the checks; the official cards instead), `fixed_reply` (no model call)
    or `error` (`text` is then the error code)."""

    message_id: uuid.UUID
    role: Literal["user", "assistant"]
    text: str
    lang: Lang
    status: Literal["answered", "fallback", "fixed_reply", "error"] | None
    created_at: datetime
    citations: list[CitationOut]


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


class ExchangeOut(BaseModel):
    """`redacted`: kinds of personal data replaced in the question (the
    notice); empty on a repeat."""

    question: MessageOut
    answer: MessageOut
    redacted: list[str]


# Long enough for a whole first question: the server redacts before it
# shortens, so a cut can never split an identifier out of reach of the
# patterns (code security review P4-R3).
Title = Annotated[str, Field(min_length=1, max_length=service.MAX_QUESTION_CHARS)]
TITLE_CHARS = 60


class ConversationCreate(BaseModel):
    title: Title
    lang: Lang | None = None  # default: the workspace locale


class ConversationRename(BaseModel):
    title: Title


class QuestionIn(BaseModel):
    # The service refuses more than MAX_QUESTION_CHARS (`invalid_question`);
    # this bound only stops oversized bodies.
    text: str = Field(max_length=4 * service.MAX_QUESTION_CHARS)


# Printable ASCII without spaces; stored as the question's `client_request_id`
# (varchar(120), so longer keys are refused here, not by the database).
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=120, pattern=r"^[\x21-\x7e]+$")
]


def get_gateway() -> Gateway:
    """Overridden in tests with the product fake."""
    return SaasOsGateway()


def _conversation(c: store.Conversation) -> ConversationOut:
    return ConversationOut(**dataclasses.asdict(c))


def _message(m: store.Message) -> MessageOut:
    return MessageOut(
        message_id=m.message_id,
        role=m.role,
        text=m.text,
        lang=m.lang,  # type: ignore[arg-type]
        status=m.status,
        created_at=m.created_at,
        citations=[CitationOut(**dataclasses.asdict(c)) for c in m.citations],
    )


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="conversation_not_found")


def _clean_title(title: str, lang: str) -> str:
    cleaned = " ".join(redact(title, lang).text.split())
    if len(cleaned) > TITLE_CHARS:
        cleaned = f"{cleaned[: TITLE_CHARS - 1].rstrip()}\u2026"
    if not cleaned:
        raise HTTPException(status_code=422, detail="invalid_title")
    return cleaned


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(context: RequestContext = Depends(_reader)) -> list[ConversationOut]:
    return [_conversation(c) for c in store.list_conversations(context.tenant_id)]


@router.post("/conversations", response_model=ConversationOut, status_code=201)
def create_conversation(
    body: ConversationCreate, context: RequestContext = Depends(_user)
) -> ConversationOut:
    lang = body.lang or read_locale(context.tenant_id)
    title = _clean_title(body.title, lang)
    return _conversation(store.create_conversation(context.tenant_id, title=title, lang=lang))


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
def read_conversation(
    conversation_id: uuid.UUID, context: RequestContext = Depends(_reader)
) -> ConversationDetailOut:
    try:
        detail = store.get_conversation(context.tenant_id, conversation_id)
    except store.ConversationNotFoundError:
        raise _not_found() from None
    return ConversationDetailOut(
        **_conversation(detail.conversation).model_dump(),
        messages=[_message(m) for m in detail.messages],
    )


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
def rename_conversation(
    conversation_id: uuid.UUID, body: ConversationRename, context: RequestContext = Depends(_user)
) -> ConversationOut:
    try:
        current = store.get_conversation(context.tenant_id, conversation_id).conversation
        title = _clean_title(body.title, current.lang)
        return _conversation(store.rename_conversation(context.tenant_id, conversation_id, title))
    except store.ConversationNotFoundError:
        raise _not_found() from None


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: uuid.UUID, context: RequestContext = Depends(_user)
) -> Response:
    try:
        store.delete_conversation(context.tenant_id, conversation_id)
    except store.ConversationNotFoundError:
        raise _not_found() from None
    return Response(status_code=204)


@router.delete("/conversations", status_code=204)
def delete_all_conversations(context: RequestContext = Depends(_user)) -> Response:
    store.delete_all_conversations(context.tenant_id)
    return Response(status_code=204)


async def _limit_questions(context: RequestContext = Depends(_user)) -> RequestContext:
    """Per tenant, per minute and per day. Fails closed when the limiter's
    backend is unavailable."""
    settings = get_settings()
    base = get_ratelimit_config()
    limits = (
        ("minute", settings.assistant_per_minute, 60),
        ("day", settings.assistant_per_day, 86_400),
    )
    try:
        for name, count, seconds in limits:
            config = dataclasses.replace(base, requests_per_window=count, window_seconds=seconds)
            await enforce_rate_limit(
                f"marocassist.assistant.{name}:{context.tenant_id}", config=config
            )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="ai_rate_limited",
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from None
    except RateLimitBackendError:
        raise service_unavailable(_LIMITER_FAILURE_RETRY_AFTER) from None
    return context


def _assistant_error(exc: AssistantError) -> HTTPException:
    headers: dict[str, str] = {}
    if exc.retry_after is not None:
        headers["Retry-After"] = str(max(1, round(exc.retry_after)))
    if exc.request_id is not None:
        headers["X-AI-Request-ID"] = str(exc.request_id)
    return HTTPException(status_code=exc.status, detail=exc.code, headers=headers or None)


@router.post("/conversations/{conversation_id}/messages", response_model=ExchangeOut)
async def ask_question(
    conversation_id: uuid.UUID,
    body: QuestionIn,
    idempotency_key: IdempotencyKey,
    context: RequestContext = Depends(_limit_questions),
    gateway: Gateway = Depends(get_gateway),
) -> ExchangeOut:
    try:
        exchange = await service.ask(
            gateway,
            user_id=context.actor_id,
            tenant_id=context.tenant_id,
            conversation_id=conversation_id,
            text=body.text,
            request_key=idempotency_key,
        )
    except store.ConversationNotFoundError:
        raise _not_found() from None
    except AssistantError as exc:
        raise _assistant_error(exc) from None
    return ExchangeOut(
        question=_message(exchange.question),
        answer=_message(exchange.answer),
        redacted=list(exchange.redacted),
    )
