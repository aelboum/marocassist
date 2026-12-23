"""Unit tests of the answer evaluation (Phase 4 WP H): outcomes, metrics,
the token budget, the report and the staging script's guards."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import pytest

from marocassist.assistant import eval_run
from marocassist.assistant.errors import AssistantError
from marocassist.assistant.evaluation import (
    AnswerCase,
    AnswerGolden,
    evaluate,
    load_answer_golden,
    render_markdown,
)
from marocassist.assistant.service import Exchange
from marocassist.assistant.store import Citation, Message
from test_assistant_pipeline import NOW

GOLDEN = Path(__file__).parent / "fixtures" / "assistant" / "answers.json"


def _exchange(status: str, *, codes: tuple[str, ...] = (), citations=(), tokens=(0, 0)) -> Exchange:  # type: ignore[no-untyped-def]
    def message(role: str, **kw: object) -> Message:
        return Message(role, "tekst", "nl", message_id=uuid.uuid4(), created_at=NOW, **kw)  # type: ignore[arg-type]

    answer = message(
        "assistant",
        status=status,
        check_codes=codes,
        citations=tuple(citations),
        template_version=None if status == "fixed_reply" else "answer_v1",
        input_tokens=tokens[0],
        output_tokens=tokens[1],
    )
    return Exchange(message("user"), answer)


def _golden(*cases: AnswerCase) -> AnswerGolden:
    return AnswerGolden(format=1, today=NOW.date(), cases=list(cases))


CASE = AnswerCase(
    id="pass-nl",
    lang="nl",
    question="Geheime vraagtekst",
    expect="answered",
    expect_items=["item.a"],
    expect_facts=["fact.a"],
)


def test_the_golden_set_fixture_loads_and_covers_every_language_and_outcome() -> None:
    golden = load_answer_golden(GOLDEN)
    assert {c.lang for c in golden.cases} == {"nl", "fr", "ar", "en"}
    assert {c.expect for c in golden.cases} == {
        "answered",
        "fallback",
        "no_evidence",
        "clarify_consulate",
    }
    for case in golden.cases:
        assert (case.recorded is None) == (case.expect in ("no_evidence", "clarify_consulate"))


def test_an_answer_is_correct_only_with_every_expected_citation() -> None:
    full = (Citation("S1", item_id="item.a"), Citation("F1", fact_id="fact.a"))
    replies = iter(
        [_exchange("answered", citations=full), _exchange("answered", citations=full[:1])]
    )

    async def ask(case: AnswerCase) -> Exchange:
        return next(replies)

    report = asyncio.run(evaluate(_golden(CASE, CASE.model_copy(update={"id": "pass-nl-2"})), ask))
    assert [o.correct for o in report.outcomes] == [True, False]
    assert report.outcomes[1].missing == ("fact.a",)
    assert report.correct_rate == 0.5
    assert report.failures() == ["correct 0.50 < 0.9"]


def test_errors_refusals_and_codes_are_measured() -> None:
    cases = [
        CASE.model_copy(update={"id": "busy"}),
        CASE.model_copy(update={"id": "blocked", "expect": "fallback"}),
        CASE.model_copy(update={"id": "none", "expect": "no_evidence"}),
        CASE.model_copy(update={"id": "label", "expect_items": [], "expect_facts": []}),
    ]
    replies = {
        "blocked": _exchange("fallback", codes=("url_not_allowed",)),
        "none": _exchange("fixed_reply", codes=("no_evidence",)),
        "label": _exchange("answered", codes=("unknown_citation",)),
    }

    async def ask(case: AnswerCase) -> Exchange:
        if case.id == "busy":
            raise AssistantError("ai_busy", 503)
        return replies[case.id]

    report = asyncio.run(evaluate(_golden(*cases), ask))
    assert [o.got for o in report.outcomes] == [
        "error:ai_busy",
        "fallback",
        "no_evidence",
        "answered",
    ]
    assert report.refusal_rate == 1.0
    assert report.fallback_rate == 0.25
    assert report.unprovided_citation_rate == 0.5  # two model answers, one with a removed label
    markdown = render_markdown(report)
    assert "vraagtekst" not in markdown and "tekst" not in markdown  # no question or answer text


def test_the_token_budget_stops_before_the_next_case() -> None:
    calls: list[str] = []

    async def ask(case: AnswerCase) -> Exchange:
        calls.append(case.id)
        return _exchange("answered", tokens=(400, 200))

    cases = [
        CASE.model_copy(update={"id": f"case-{i}", "expect_items": [], "expect_facts": []})
        for i in range(5)
    ]
    report = asyncio.run(evaluate(_golden(*cases), ask, max_tokens=1000))
    assert calls == ["case-0", "case-1"]
    assert report.stopped_early
    assert report.tokens == (800, 400)
    assert "stopped: token budget" in render_markdown(report)


def test_the_staging_script_refuses_production_and_a_zero_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    args = [str(GOLDEN), "--tenant-id", str(uuid.uuid4()), "--user-id", str(uuid.uuid4())]
    monkeypatch.setattr(eval_run, "_run", lambda a: pytest.fail("must not run"))
    for refused in ("production", "Production ", "prod", ""):
        monkeypatch.setenv("ENVIRONMENT", refused)
        assert eval_run.main([*args, "--max-tokens", "1000"]) == 2
    monkeypatch.delenv("ENVIRONMENT")
    assert eval_run.main([*args, "--max-tokens", "1000"]) == 2
    monkeypatch.setenv("ENVIRONMENT", "staging")
    assert eval_run.main([*args, "--max-tokens", "0"]) == 2
