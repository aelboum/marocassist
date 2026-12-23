"""Conversations, messages and citations of the assistant (Phase 4 WP C).

Every read and write runs under `tenant_session_scope`, so forced RLS
limits it to the caller's tenant, and every query also names `tenant_id`.
A conversation of another tenant is indistinguishable from a missing one
(`ConversationNotFoundError`, a 404 at the API).

What is stored is decided by the caller (`assistant.service`, WP E): the
redacted question and the shown answer, never the unredacted question,
the evidence pack or the prompt (architecture report 5.3).

Retention: `delete_expired` removes conversations whose last activity is
more than `RETENTION_DAYS` old, in every tenant; the worker runs it daily
(`marocassist.jobs`). The database deletes messages and citations with
their conversation.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from saas_os.core.tenancy import list_tenant_ids
from saas_os.infra.db import (
    IntegrityError,
    Session,
    clock_timestamp,
    delete,
    select,
    tenant_session_scope,
    update,
)

from marocassist.assistant.models import (
    AssistantConversation,
    AssistantMessage,
    AssistantMessageCitation,
)

logger = logging.getLogger(__name__)

# 12 months after the last activity (architecture report 5.4).
RETENTION_DAYS = 365

Role = Literal["user", "assistant"]
Status = Literal["answered", "fallback", "fixed_reply", "error"]


class ConversationNotFoundError(Exception):
    """No conversation with that id in this tenant."""


class DuplicateRequestError(Exception):
    """A question with this idempotency key is already stored in the
    conversation (a concurrent repeat of the same POST)."""


@dataclass(frozen=True)
class Citation:
    label: str
    item_id: str | None = None
    fact_id: str | None = None
    source_id: str | None = None


@dataclass(frozen=True)
class NewMessage:
    """What the pipeline stores for one message. A user message carries
    only `role`, `text` and `lang`; the database refuses a status on it
    and requires one on an answer."""

    role: Role
    text: str
    lang: str
    status: Status | None = None
    template_version: str | None = None
    content_version: str | None = None
    use_case: str | None = None
    alias: str | None = None
    provider_key: str | None = None
    model_id: str | None = None
    inference_request_id: str | None = None
    client_request_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None
    check_codes: tuple[str, ...] = ()
    citations: tuple[Citation, ...] = ()


@dataclass(frozen=True)
class Message(NewMessage):
    message_id: uuid.UUID = field(kw_only=True)
    created_at: datetime = field(kw_only=True)


@dataclass(frozen=True)
class Conversation:
    conversation_id: uuid.UUID
    title: str
    lang: str
    created_at: datetime
    last_activity_at: datetime


@dataclass(frozen=True)
class ConversationDetail:
    conversation: Conversation
    messages: tuple[Message, ...]


def _conversation(row: AssistantConversation) -> Conversation:
    return Conversation(
        conversation_id=row.conversation_id,
        title=row.title,
        lang=row.lang,
        created_at=row.created_at,
        last_activity_at=row.last_activity_at,
    )


def _message(row: AssistantMessage, citations: Sequence[AssistantMessageCitation]) -> Message:
    return Message(
        message_id=row.message_id,
        created_at=row.created_at,
        role=row.role,
        text=row.text,
        lang=row.lang,
        status=row.status,
        template_version=row.template_version,
        content_version=row.content_version,
        use_case=row.use_case,
        alias=row.alias,
        provider_key=row.provider_key,
        model_id=row.model_id,
        inference_request_id=row.inference_request_id,
        client_request_id=row.client_request_id,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        finish_reason=row.finish_reason,
        check_codes=tuple(row.check_codes),
        citations=tuple(
            Citation(label=c.label, item_id=c.item_id, fact_id=c.fact_id, source_id=c.source_id)
            for c in citations
        ),
    )


def _get(
    session: Session, tenant_id: uuid.UUID, conversation_id: uuid.UUID
) -> AssistantConversation:
    row = session.execute(
        select(AssistantConversation).where(
            AssistantConversation.tenant_id == tenant_id,
            AssistantConversation.conversation_id == conversation_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ConversationNotFoundError
    return row


def create_conversation(tenant_id: uuid.UUID, *, title: str, lang: str) -> Conversation:
    with tenant_session_scope(tenant_id) as session:
        row = AssistantConversation(
            tenant_id=tenant_id, conversation_id=uuid.uuid4(), title=title, lang=lang
        )
        session.add(row)
        session.flush()
        return _conversation(row)


def list_conversations(tenant_id: uuid.UUID) -> list[Conversation]:
    """Most recently active first."""
    with tenant_session_scope(tenant_id) as session:
        rows = session.execute(
            select(AssistantConversation)
            .where(AssistantConversation.tenant_id == tenant_id)
            .order_by(
                AssistantConversation.last_activity_at.desc(),
                AssistantConversation.conversation_id,
            )
        ).scalars()
        return [_conversation(row) for row in rows.all()]


def _messages(
    session: Session, tenant_id: uuid.UUID, conversation_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[Message]]:
    rows = (
        session.execute(
            select(AssistantMessage)
            .where(
                AssistantMessage.tenant_id == tenant_id,
                AssistantMessage.conversation_id.in_(conversation_ids),
            )
            .order_by(AssistantMessage.created_at, AssistantMessage.message_id)
        )
        .scalars()
        .all()
    )
    citations: dict[uuid.UUID, list[AssistantMessageCitation]] = {}
    if rows:
        for citation in session.execute(
            select(AssistantMessageCitation)
            .where(
                AssistantMessageCitation.tenant_id == tenant_id,
                AssistantMessageCitation.message_id.in_([r.message_id for r in rows]),
            )
            .order_by(AssistantMessageCitation.label)
        ).scalars():
            citations.setdefault(citation.message_id, []).append(citation)
    grouped: dict[uuid.UUID, list[Message]] = {}
    for row in rows:
        grouped.setdefault(row.conversation_id, []).append(
            _message(row, citations.get(row.message_id, []))
        )
    return grouped


def get_conversation(tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> ConversationDetail:
    with tenant_session_scope(tenant_id) as session:
        row = _get(session, tenant_id, conversation_id)
        messages = _messages(session, tenant_id, [conversation_id]).get(conversation_id, [])
        return ConversationDetail(conversation=_conversation(row), messages=tuple(messages))


def rename_conversation(
    tenant_id: uuid.UUID, conversation_id: uuid.UUID, title: str
) -> Conversation:
    with tenant_session_scope(tenant_id) as session:
        row = _get(session, tenant_id, conversation_id)
        row.title = title
        session.flush()
        return _conversation(row)


def delete_conversation(tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    with tenant_session_scope(tenant_id) as session:
        result: Any = session.execute(
            delete(AssistantConversation).where(
                AssistantConversation.tenant_id == tenant_id,
                AssistantConversation.conversation_id == conversation_id,
            )
        )
        if not result.rowcount:
            raise ConversationNotFoundError


def delete_all_conversations(tenant_id: uuid.UUID) -> int:
    """The user's "delete all"; also the purge participant step. Idempotent."""
    with tenant_session_scope(tenant_id) as session:
        result: Any = session.execute(
            delete(AssistantConversation).where(AssistantConversation.tenant_id == tenant_id)
        )
        return int(result.rowcount or 0)


def add_message(tenant_id: uuid.UUID, conversation_id: uuid.UUID, new: NewMessage) -> Message:
    """Store one message with its citations and move the conversation's
    last activity, in one transaction."""
    with tenant_session_scope(tenant_id) as session:
        moved: Any = session.execute(
            update(AssistantConversation)
            .where(
                AssistantConversation.tenant_id == tenant_id,
                AssistantConversation.conversation_id == conversation_id,
            )
            .values(last_activity_at=clock_timestamp())
        )
        if not moved.rowcount:
            raise ConversationNotFoundError
        message_id = uuid.uuid4()
        fields = asdict(new)
        fields.pop("citations")
        fields["check_codes"] = list(new.check_codes)
        row = AssistantMessage(
            tenant_id=tenant_id, message_id=message_id, conversation_id=conversation_id, **fields
        )
        session.add(row)
        try:
            session.flush()  # the message before its citations (composite FK)
        except IntegrityError as exc:
            # The same question key twice; any other violation is a bug.
            diag = getattr(exc.orig, "diag", None)
            if getattr(diag, "constraint_name", None) == "ux_assistant_msg_request":
                raise DuplicateRequestError from exc
            raise
        citations = [
            AssistantMessageCitation(
                tenant_id=tenant_id,
                message_id=message_id,
                label=c.label,
                item_id=c.item_id,
                fact_id=c.fact_id,
                source_id=c.source_id,
            )
            for c in new.citations
        ]
        session.add_all(citations)
        session.flush()
        return _message(row, citations)


def find_request(
    tenant_id: uuid.UUID, conversation_id: uuid.UUID, client_request_id: str
) -> tuple[Message, Message | None] | None:
    """The question stored under this idempotency key and its answer (the
    assistant message whose `client_request_id` is `ma:<question id>`), or
    None when the key is new."""
    with tenant_session_scope(tenant_id) as session:
        _get(session, tenant_id, conversation_id)
        messages = _messages(session, tenant_id, [conversation_id]).get(conversation_id, [])
    question = next(
        (m for m in messages if m.role == "user" and m.client_request_id == client_request_id),
        None,
    )
    if question is None:
        return None
    answer_key = answer_request_id(question.message_id)
    answer = next((m for m in messages if m.client_request_id == answer_key), None)
    return question, answer


def answer_request_id(question_id: uuid.UUID) -> str:
    """The `client_request_id` of the answer to a question, also sent to
    SaaS-OS, so a repeated request is correlated with the first."""
    return f"ma:{question_id}"


def export_conversations(tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    """Every conversation with its messages and citations, for the data
    export (JSON-ready)."""
    with tenant_session_scope(tenant_id) as session:
        conversations = (
            session.execute(
                select(AssistantConversation)
                .where(AssistantConversation.tenant_id == tenant_id)
                .order_by(AssistantConversation.created_at, AssistantConversation.conversation_id)
            )
            .scalars()
            .all()
        )
        messages = _messages(session, tenant_id, [c.conversation_id for c in conversations])
        return [
            {
                "id": str(c.conversation_id),
                "title": c.title,
                "lang": c.lang,
                "created_at": c.created_at.isoformat(),
                "last_activity_at": c.last_activity_at.isoformat(),
                "messages": [
                    {
                        **asdict(m),
                        "message_id": str(m.message_id),
                        "created_at": m.created_at.isoformat(),
                    }
                    for m in messages.get(c.conversation_id, [])
                ],
            }
            for c in conversations
        ]


def delete_expired(now: datetime | None = None) -> int:
    """Retention: delete, tenant by tenant under each tenant's RLS scope,
    the conversations without activity for `RETENTION_DAYS`. Returns the
    number deleted. Idempotent; logs counts only."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=RETENTION_DAYS)
    deleted = 0
    # shortcut: one statement per tenant, unbatched; batch it (as SaaS-OS's
    # attempt retention does) if one tenant can hold very many conversations.
    for tenant_id in list_tenant_ids():
        with tenant_session_scope(tenant_id) as session:
            result: Any = session.execute(
                delete(AssistantConversation).where(
                    AssistantConversation.tenant_id == tenant_id,
                    AssistantConversation.last_activity_at < cutoff,
                )
            )
            deleted += int(result.rowcount or 0)
    logger.info("assistant_retention_run", extra={"deleted": deleted})
    return deleted
