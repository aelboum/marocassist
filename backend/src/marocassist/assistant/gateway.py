"""The assistant's only door to SaaS-OS governed inference.

This module and `assistant.errors` are the only product modules that import
`saas_os.inference` (apart from `assistant.consent`, which imports only
`saas_os.inference.settings`). It registers the use case (WP A), builds
the `InferenceRequest` and calls `run_inference` with the user's own caller
(WP E). SaaS-OS errors leave as `AssistantError` (`assistant.errors`), so
the rest of the product never sees a SaaS-OS type.

`Gateway` is the port the pipeline depends on; tests replace
`SaasOsGateway` with a fake that records the prompt (redaction canaries are
asserted there).

The use case states a ceiling, and registering it authorizes nothing: a
request is allowed only when the tenant's AI policy grants the use case, the
classification and a destination (architecture report section 5.2).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Final, Literal, Protocol

from saas_os.core.authority import UserCaller
from saas_os.inference import (
    ContentPart,
    InferenceError,
    InferenceRequest,
    Message,
    UseCase,
    register_use_case,
    run_inference,
)

from marocassist.assistant.errors import from_inference
from marocassist.config import get_ai_settings

USE_CASE_NAME = "marocassist.assistant.answer"

# Evidence goes in the system message (`none`); the question and earlier
# turns are `tenant_data`; `sensitive` is never sent. 32 parts covers the
# system message, six earlier turns and the question with room to spare;
# 48,000 bytes bounds the evidence, the 6,000-character history and the
# question together.
ASSISTANT_USE_CASE = UseCase(
    name=USE_CASE_NAME,
    max_classification="tenant_data",
    max_parts=32,
    max_input_bytes=48_000,
)


def register_assistant_use_case() -> None:
    """Register the use case in this process. Idempotent: SaaS-OS ignores an
    identical second registration and refuses a different definition under
    the same name."""
    register_use_case(ASSISTANT_USE_CASE)


# Architecture report section 5.2.
MAX_OUTPUT_TOKENS: Final = 700
TEMPERATURE: Final = 0.2
DEADLINE_SECONDS: Final = 30.0


@dataclass(frozen=True)
class Turn:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class Prompt:
    """What `assistant.prompt.render` builds. Defined here so this module
    (imported by `assistant.consent`, and so by `accounts`) never imports
    knowledge."""

    system: str
    turns: tuple[Turn, ...]  # the last one is the question
    template_version: str


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str
    request_id: str
    alias: str
    provider_key: str
    model_id: str
    input_tokens: int | None
    output_tokens: int | None


class Gateway(Protocol):
    async def complete(
        self, prompt: Prompt, *, user_id: uuid.UUID, tenant_id: uuid.UUID, client_request_id: str
    ) -> Completion:
        """Raises `AssistantError`."""
        ...


def build_request(prompt: Prompt, *, alias: str, client_request_id: str) -> InferenceRequest:
    """The system message holds only the policy and the evidence (`none`);
    every turn carries user text or answers to it (`tenant_data`)."""
    messages = [Message("system", (ContentPart("text", "none", text=prompt.system),))]
    messages += [
        Message(turn.role, (ContentPart("text", "tenant_data", text=turn.text),))
        for turn in prompt.turns
    ]
    return InferenceRequest(
        alias=alias,
        use_case=USE_CASE_NAME,
        messages=tuple(messages),
        max_output_tokens=MAX_OUTPUT_TOKENS,
        temperature=TEMPERATURE,
        deadline_seconds=DEADLINE_SECONDS,
        client_request_id=client_request_id,
    )


class SaasOsGateway:
    async def complete(
        self, prompt: Prompt, *, user_id: uuid.UUID, tenant_id: uuid.UUID, client_request_id: str
    ) -> Completion:
        request = build_request(
            prompt, alias=get_ai_settings().alias, client_request_id=client_request_id
        )
        try:
            result = await run_inference(UserCaller(user_id), tenant_id=tenant_id, request=request)
        except InferenceError as exc:
            raise from_inference(exc) from exc
        return Completion(
            text="".join(part.text or "" for part in result.output if part.kind == "text"),
            finish_reason=result.finish_reason,
            request_id=str(result.request_id),
            alias=result.alias,
            provider_key=result.provider_key,
            model_id=result.model_id,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
        )
