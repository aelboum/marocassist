"""MarocAssist background jobs.

The worker runs every SaaS-OS platform job (outbox, notification email,
session cleanup, audit digests) plus these. A product job is added with
`saas_os.infra.jobs.register_tenant_job` or `register_system_job`, a
`marocassist_` name prefix and an idempotent handler that takes any tenant
from the validated job context or from configuration, never a payload.

- `marocassist_knowledge_review` (Phase 3 WP F): a system job scheduled
  every minute (`system_cron` only offers sub-minute periods). It writes
  the daily editor review report once per UTC day in the editorial tenant
  and is a cheap no-op otherwise, or when no editorial tenant is set.
- `marocassist_assistant_retention` (Phase 4 WP C): a system job on the
  same minutely tick that deletes assistant conversations without activity
  for 12 months (`assistant.store.delete_expired`), once per UTC day per
  worker process; a repeat run is harmless (idempotent).

Importing this module may resolve `REDIS_URL`; import it from the worker
entrypoint only.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from typing import Any

from saas_os.infra.jobs import SystemJobContext, register_system_job
from saas_os.infra.jobs.queue import system_cron

from marocassist.assistant.store import delete_expired
from marocassist.knowledge.review import run_daily_review

REVIEW_TICK_SECONDS = 60


async def marocassist_knowledge_review(_context: SystemJobContext) -> None:
    await asyncio.to_thread(run_daily_review)


KNOWLEDGE_REVIEW_JOB = register_system_job(marocassist_knowledge_review)

_retention_ran_on: date | None = None


async def marocassist_assistant_retention(_context: SystemJobContext) -> None:
    global _retention_ran_on  # noqa: PLW0603 -- per-process "already ran today" marker
    today = datetime.now(UTC).date()
    if _retention_ran_on == today:
        return
    await asyncio.to_thread(delete_expired)
    _retention_ran_on = today


ASSISTANT_RETENTION_JOB = register_system_job(marocassist_assistant_retention)

# A scheduled job is passed to the worker as a cron job only, never also as
# a function: arq keys both by name, and SaaS-OS refuses the duplicate.
JOB_FUNCTIONS: list[Any] = []
CRON_JOBS: list[Any] = [
    system_cron(KNOWLEDGE_REVIEW_JOB, every_seconds=REVIEW_TICK_SECONDS),
    system_cron(ASSISTANT_RETENTION_JOB, every_seconds=REVIEW_TICK_SECONDS),
]
