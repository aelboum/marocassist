"""The assistant's only door to SaaS-OS governed inference.

This module and `assistant.errors` are the only product modules that import
`saas_os.inference` (apart from `assistant.consent`, which imports only
`saas_os.inference.settings`). Work package A adds the use-case
registration; the request building and the `run_inference` call follow in
work package E.

The use case states a ceiling, and registering it authorizes nothing: a
request is allowed only when the tenant's AI policy grants the use case, the
classification and a destination (architecture report section 5.2).
"""

from __future__ import annotations

from saas_os.inference import UseCase, register_use_case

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
