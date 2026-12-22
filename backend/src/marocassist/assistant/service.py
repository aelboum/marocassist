"""The assistant pipeline (Phase 4 WP E; architecture report section 5).

`ask` answers one question in a conversation:

1. **Repeat:** a question key (`Idempotency-Key`) already stored returns
   the stored answer; no second model call and no second charge.
2. **Validate** the question (not empty, at most `MAX_QUESTION_CHARS`).
3. **AI on:** consent and policy (`consent.ensure_ai_on`), else `ai_off`
   or `ai_unavailable`, with nothing stored.
4. **Redact** (`assistant.redact`); only the redacted question is stored
   and sent (decision P4-D4).
5. **Evidence** (`knowledge.evidence.build_evidence`), fresh per question.
   An empty pack gets the fixed `no_evidence` reply and a pack that needs a
   consulate gets `clarify_consulate`, both without a model call.
6. **Prompt and gateway:** the versioned template, the evidence and the
   trimmed history; one `Gateway.complete` call, no product retry.
7. **Checks** (`knowledge.output_checks.check_answer`): a blocked answer
   is replaced by the fallback reply with the official cards (status
   `fallback`, decision P4-D6). A truncated answer (`length`) loses its
   unfinished last sentence first; `content_filter` or an empty answer is a
   fallback too.
8. **Store** the answer with its status, versions, token counts, check
   codes and citations. A gateway error is stored as an `error` answer
   whose text is the error code, then raised; a repeat raises it again.

Synchronous database and search work runs in a thread, so the event loop
is not blocked. Logs carry status, codes and SaaS-OS request ids only:
never question or answer text.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from marocassist.accounts.profile import read_profile
from marocassist.assistant import consent, store
from marocassist.assistant.errors import STATUS, AssistantError
from marocassist.assistant.gateway import USE_CASE_NAME, Completion, Gateway
from marocassist.assistant.prompt import TEMPLATE_VERSION, render
from marocassist.assistant.redact import redact
from marocassist.assistant.store import Citation, Message, NewMessage, Status
from marocassist.knowledge.evidence import EvidencePack, build_evidence
from marocassist.knowledge.fts import SearchTimeout
from marocassist.knowledge.output_checks import (
    CLARIFY_CONSULATE,
    NO_EVIDENCE,
    check_answer,
    cited_labels,
    fallback_reply,
)

logger = logging.getLogger(__name__)

MAX_QUESTION_CHARS: Final = 2000
_SENTENCE_END: Final = re.compile(r"[.!?\u061f\n]")
_HISTORY_STATUSES: Final = frozenset({"answered", "fallback", "fixed_reply"})


@dataclass(frozen=True)
class Exchange:
    question: Message
    answer: Message
    redacted: tuple[str, ...] = ()  # kinds replaced in the question (notice)


def _validate(text: str) -> str:
    question = text.strip()
    if not question or len(question) > MAX_QUESTION_CHARS:
        raise AssistantError("invalid_question", 422)
    return question


def _history(messages: Sequence[Message]) -> list[tuple[str, str]]:
    """Earlier (question, shown answer) pairs, oldest first; questions
    without an answer or with an error are left out."""
    answers = {m.client_request_id: m for m in messages if m.role == "assistant"}
    pairs = []
    for message in messages:
        if message.role != "user":
            continue
        answer = answers.get(store.answer_request_id(message.message_id))
        if answer is not None and answer.status in _HISTORY_STATUSES:
            pairs.append((message.text, answer.text))
    return pairs


def _drop_truncated(text: str) -> str:
    """Remove an unfinished last sentence of an answer cut off at the token
    limit; keep the text when it has no finished sentence at all."""
    ends = [m.end() for m in _SENTENCE_END.finditer(text)]
    return text[: ends[-1]].rstrip() if ends else text


def _citations(text: str, pack: EvidencePack) -> tuple[Citation, ...]:
    source_ids = {f"C{c.label}": c.source_id for c in pack.cards}
    citations = []
    for label in cited_labels(text):
        source = next((s for s in pack.sources if s.label == label), None)
        if source is not None:
            first = source_ids.get(source.cards[0]) if source.cards else None
            citations.append(Citation(label, item_id=source.item_id, source_id=first))
            continue
        fact = pack.fact(label)
        if fact is not None and fact.fact_id is not None:
            first = source_ids.get(fact.cards[0]) if fact.cards else None
            citations.append(Citation(label, fact_id=fact.fact_id, source_id=first))
    return tuple(citations)


def _answer(pack: EvidencePack, completion: Completion) -> tuple[str, Status, tuple[str, ...]]:
    text = completion.text
    if completion.finish_reason == "length":
        text = _drop_truncated(text)
    if completion.finish_reason == "content_filter":
        return fallback_reply(pack), "fallback", ("content_filter",)
    if not text.strip():
        return fallback_reply(pack), "fallback", ("empty_answer",)
    checked = check_answer(text, pack)
    status: Status = "fallback" if checked.blocked else "answered"
    return checked.text, status, tuple(sorted(checked.codes))


def _replay(found: tuple[Message, Message | None]) -> Exchange:
    question, answer = found
    if answer is None:
        raise AssistantError("request_in_progress", 409)
    if answer.status == "error":
        raise AssistantError(answer.text, STATUS.get(answer.text, 502))
    return Exchange(question, answer)


async def ask(
    gateway: Gateway,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    conversation_id: uuid.UUID,
    text: str,
    request_key: str,
) -> Exchange:
    """Raises `AssistantError` and `store.ConversationNotFoundError`."""
    found = await asyncio.to_thread(store.find_request, tenant_id, conversation_id, request_key)
    if found is not None:
        return _replay(found)
    question = _validate(text)
    state = await asyncio.to_thread(consent.ensure_ai_on, user_id, tenant_id)
    if state == "unavailable":
        raise AssistantError("ai_unavailable", 503)
    if state != "on":
        raise AssistantError("ai_off", 409)

    detail = await asyncio.to_thread(store.get_conversation, tenant_id, conversation_id)
    lang = detail.conversation.lang
    redaction = redact(question, lang)
    try:
        stored = await asyncio.to_thread(
            store.add_message,
            tenant_id,
            conversation_id,
            NewMessage("user", redaction.text, lang, client_request_id=request_key),
        )
    except store.DuplicateRequestError as exc:
        raise AssistantError("request_in_progress", 409) from exc
    answer_key = store.answer_request_id(stored.message_id)

    async def save(new: NewMessage) -> Exchange:
        answer = await asyncio.to_thread(store.add_message, tenant_id, conversation_id, new)
        logger.info(
            "assistant_answer",
            extra={
                "status": new.status,
                "check_codes": list(new.check_codes),
                "finish_reason": new.finish_reason,
                "inference_request_id": new.inference_request_id,
            },
        )
        return Exchange(stored, answer, redaction.kinds)

    def failed(code: str, request_id: str | None = None) -> NewMessage:
        return NewMessage(
            "assistant",
            code,
            lang,
            status="error",
            template_version=TEMPLATE_VERSION,
            use_case=USE_CASE_NAME,
            inference_request_id=request_id,
            client_request_id=answer_key,
            check_codes=(code,),
        )

    profile = await asyncio.to_thread(read_profile, tenant_id)
    try:
        pack = await asyncio.to_thread(
            build_evidence,
            redaction.text,
            lang=lang,
            consulate=profile.consulate if profile else None,
        )
    except SearchTimeout as exc:
        await save(failed("ai_busy"))
        raise AssistantError("ai_busy", 503) from exc

    def fixed(reply: str, code: str) -> NewMessage:
        return NewMessage(
            "assistant",
            reply,
            lang,
            status="fixed_reply",
            content_version=pack.content_version,
            client_request_id=answer_key,
            check_codes=(code,),
        )

    if pack.empty:
        return await save(fixed(NO_EVIDENCE[lang], "no_evidence"))
    if pack.needs_clarification:
        return await save(fixed(CLARIFY_CONSULATE[lang], "clarify_consulate"))

    prompt = render(pack, question=redaction.text, history=_history(detail.messages))
    try:
        completion = await gateway.complete(
            prompt, user_id=user_id, tenant_id=tenant_id, client_request_id=answer_key
        )
    except AssistantError as exc:
        await save(failed(exc.code, str(exc.request_id) if exc.request_id else None))
        raise
    except Exception as exc:
        # An unexpected failure still answers the stored question, so a
        # repeat of the key replays an error instead of `request_in_progress`
        # for ever (code security review P4-R4). Only the class is logged.
        logger.error("assistant_gateway_failed", extra={"error": type(exc).__name__})
        await save(failed("ai_error"))
        raise AssistantError("ai_error", 502) from exc
    text, status, codes = _answer(pack, completion)
    return await save(
        NewMessage(
            "assistant",
            text,
            lang,
            status=status,
            template_version=prompt.template_version,
            content_version=pack.content_version,
            use_case=USE_CASE_NAME,
            alias=completion.alias,
            provider_key=completion.provider_key,
            model_id=completion.model_id,
            inference_request_id=completion.request_id,
            client_request_id=answer_key,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            finish_reason=completion.finish_reason,
            check_codes=codes,
            citations=_citations(text, pack) if status == "answered" else (),
        )
    )
