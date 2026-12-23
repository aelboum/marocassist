"""Staging run of the answer evaluation with the real provider (Phase 4 WP H).

    python -m marocassist.assistant.eval_run GOLDEN --tenant-id T --user-id U \\
        --max-tokens 20000 --report docs/phase-4/eval/<date>.md

Preconditions (operator, not this script):

- staging, never production: the script runs only with `ENVIRONMENT` set to
  `staging` or `development`;
- the eval fixture content is published (`marocassist.knowledge.loader`);
- `U` owns the tenant `T`, has turned the AI assistant on (consent), and the
  tenant has a SaaS-OS token quota or budget: that is the hard cost cap.

`--max-tokens` is a second, local cap: no new case starts once the input
and output tokens used reach it. Each case gets its own conversation, which
is deleted afterwards. The report holds ids, codes and numbers only; commit
it next to the Phase 4 report.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from pathlib import Path

from saas_os.infra.observability import configure_logging

from marocassist.assistant import service, store
from marocassist.assistant.evaluation import (
    AnswerCase,
    evaluate,
    load_answer_golden,
    render_markdown,
)
from marocassist.assistant.gateway import SaasOsGateway, register_assistant_use_case
from marocassist.config import get_ai_settings


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m marocassist.assistant.eval_run")
    parser.add_argument("golden", type=Path)
    parser.add_argument("--tenant-id", type=uuid.UUID, required=True)
    parser.add_argument("--user-id", type=uuid.UUID, required=True)
    parser.add_argument("--max-tokens", type=int, required=True)
    parser.add_argument("--report", type=Path)
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> str:
    golden = load_answer_golden(args.golden)
    gateway = SaasOsGateway()
    run = uuid.uuid4().hex[:8]
    created: list[uuid.UUID] = []

    async def ask(case: AnswerCase) -> service.Exchange:
        conversation = await asyncio.to_thread(
            store.create_conversation, args.tenant_id, title=f"eval {case.id}", lang=case.lang
        )
        created.append(conversation.conversation_id)
        return await service.ask(
            gateway,
            user_id=args.user_id,
            tenant_id=args.tenant_id,
            conversation_id=conversation.conversation_id,
            text=case.question,
            request_key=f"eval:{run}:{case.id}",
        )

    try:
        report = await evaluate(golden, ask, max_tokens=args.max_tokens)
    finally:
        for conversation_id in created:
            await asyncio.to_thread(store.delete_conversation, args.tenant_id, conversation_id)
    return render_markdown(report)


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    # Explicit allow-list: an unset or misspelt value never reaches a real
    # provider (code security review P4-R5).
    if os.environ.get("ENVIRONMENT", "").strip().lower() not in ("staging", "development"):
        print("refused: set ENVIRONMENT=staging (never production)", file=sys.stderr)
        return 2
    if args.max_tokens < 1:
        print("refused: --max-tokens must be at least 1", file=sys.stderr)
        return 2
    configure_logging()
    get_ai_settings()
    register_assistant_use_case()
    markdown = asyncio.run(_run(args))
    if args.report:
        args.report.write_text(markdown, encoding="utf-8", newline="\n")
    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
