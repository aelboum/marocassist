"""User-facing error codes of the assistant (Phase 4 WP E; architecture
report section 5.9).

`from_inference` maps every public SaaS-OS `Inference*Error` to one
`AssistantError`: a fixed message code the web app translates, the HTTP
status, `retry_after` when SaaS-OS passed one, and the SaaS-OS request id
for support. The code never carries the error message or any content.

`ai_off` (policy absent, disabled or the use case not granted) sends the
user to the AI consent; the operator hold `tenant_ai_held` is not the
user's to fix (`ai_unavailable`). There is no product retry: SaaS-OS
already retried, and `possibly_accepted` must not be resent automatically
(`ai_unconfirmed`).

A unit test iterates over every public error class, so a new upstream
class cannot go unmapped.
"""

from __future__ import annotations

import uuid
from typing import Final

from saas_os.inference import InferenceError

HELD_REASON: Final = "tenant_ai_held"

# Category to (code, HTTP status).
CATEGORIES: Final[dict[str, tuple[str, int]]] = {
    "policy_denied": ("ai_off", 409),
    "quota_exceeded": ("ai_quota", 429),
    "entitlement_denied": ("ai_not_in_plan", 403),
    "capacity_exhausted": ("ai_busy", 503),
    "rate_limited": ("ai_busy", 503),
    "provider_overloaded": ("ai_busy", 503),
    "timeout": ("ai_busy", 503),
    "transient_pre_acceptance": ("ai_busy", 503),
    "possibly_accepted": ("ai_unconfirmed", 502),
    "caller_not_authorized": ("ai_error", 502),
    "invalid_request": ("ai_error", 502),
    "unsupported_capability": ("ai_error", 502),
    "provider_auth": ("ai_error", 502),
    "endpoint_security": ("ai_error", 502),
    "response_too_large": ("ai_error", 502),
    "stream_interrupted": ("ai_error", 502),
    "cancelled": ("ai_error", 502),
    "internal": ("ai_error", 502),
}


class AssistantError(Exception):
    """A request the assistant could not answer, as a fixed code."""

    def __init__(
        self,
        code: str,
        status: int,
        *,
        retry_after: float | None = None,
        request_id: uuid.UUID | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.retry_after = retry_after
        self.request_id = request_id


def from_inference(exc: InferenceError) -> AssistantError:
    if exc.category == "policy_denied" and exc.reason == HELD_REASON:
        code, status = "ai_unavailable", 503
    else:
        code, status = CATEGORIES.get(exc.category, ("ai_error", 502))
    return AssistantError(code, status, retry_after=exc.retry_after, request_id=exc.request_id)


# Every code the assistant raises, with its HTTP status: the categories'
# codes and the pipeline's own.
STATUS: Final[dict[str, int]] = {
    **dict(CATEGORIES.values()),
    "ai_unavailable": 503,
    "invalid_question": 422,
    "request_in_progress": 409,
}
