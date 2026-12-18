"""Product fake of the assistant gateway (gap G-1): no model, no SaaS-OS
inference. It records every prompt it receives, so tests can assert what
would have left the product, and answers with scripted replies or raises a
scripted `AssistantError`."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field

from marocassist.assistant.errors import AssistantError
from marocassist.assistant.gateway import Completion, Prompt


@dataclass
class FakeGateway:
    replies: list[str | AssistantError] = field(default_factory=list)
    finish_reason: str = "stop"
    calls: list[tuple[Prompt, str]] = field(default_factory=list)

    @classmethod
    def answering(cls, *replies: str | AssistantError) -> FakeGateway:
        return cls(replies=list(replies))

    def sent(self) -> Iterable[str]:
        """Every text the fake received, system message included."""
        for prompt, _key in self.calls:
            yield prompt.system
            yield from (turn.text for turn in prompt.turns)

    async def complete(
        self, prompt: Prompt, *, user_id: uuid.UUID, tenant_id: uuid.UUID, client_request_id: str
    ) -> Completion:
        self.calls.append((prompt, client_request_id))
        reply = self.replies.pop(0)
        if isinstance(reply, AssistantError):
            raise reply
        return Completion(
            text=reply,
            finish_reason=self.finish_reason,
            request_id=str(uuid.uuid4()),
            alias="ma-chat",
            provider_key="fake",
            model_id="fake-model",
            input_tokens=100,
            output_tokens=20,
        )
