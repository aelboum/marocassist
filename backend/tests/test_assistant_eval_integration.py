"""Answer evaluation, structure run (Phase 4 WP H).

Publishes the Phase 3 eval fixture content, then runs the answer golden set
(tests/fixtures/assistant/answers.json) through the real pipeline: real
evidence, prompt rendering, checks and storage, with the product fake
replaying each case's recorded answer. Deterministic, so every threshold
must hold. The markdown report goes to `ASSISTANT_EVAL_REPORT` and the CI
step summary when set.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from assistant_fake import FakeGateway
from test_knowledge_eval_integration import (  # noqa: F401 -- pytest fixtures
    _migrated,
    _tenant,
    admin,
    published,
)

pytestmark = pytest.mark.integration

GOLDEN = Path(__file__).parent / "fixtures" / "assistant" / "answers.json"


def _write_report(markdown: str) -> None:
    for target in (os.environ.get("ASSISTANT_EVAL_REPORT"), os.environ.get("GITHUB_STEP_SUMMARY")):
        if target:
            with Path(target).open("a", encoding="utf-8") as handle:
                handle.write(markdown)


@pytest.mark.usefixtures("published")
def test_the_answer_golden_set_passes_with_recorded_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from marocassist.assistant import consent, service, store
    from marocassist.assistant.evaluation import (
        AnswerCase,
        evaluate,
        load_answer_golden,
        render_markdown,
    )

    golden = load_answer_golden(GOLDEN)
    tenant = _tenant()
    monkeypatch.setattr(consent, "ensure_ai_on", lambda user_id, tenant_id: "on")
    fakes: dict[str, FakeGateway] = {}

    async def ask(case: AnswerCase) -> service.Exchange:
        fake = fakes[case.id] = FakeGateway.answering(*([case.recorded] if case.recorded else []))
        conversation = store.create_conversation(tenant, title=case.id, lang=case.lang)
        return await service.ask(
            fake,
            user_id=tenant,  # consent is patched; the user id is not read
            tenant_id=tenant,
            conversation_id=conversation.conversation_id,
            text=case.question,
            request_key=f"eval:{case.id}",
        )

    report = asyncio.run(evaluate(golden, ask))
    markdown = render_markdown(report)
    _write_report(markdown)

    assert report.failures() == [], markdown
    assert report.correct_rate == 1.0, markdown
    assert report.unprovided_citation_rate > 0  # the unknown-label case is counted
    for case in golden.cases:  # fixed replies never call the model
        called = len(fakes[case.id].calls)
        assert called == (0 if case.expect in ("no_evidence", "clarify_consulate") else 1), case.id
    assert all(case.question not in markdown for case in golden.cases)
    store.delete_all_conversations(tenant)
