"""Answer evaluation (Phase 4 WP H; implementation plan section 2, H).

An answer golden set lists questions per language with what a good answer
must be: `answered` with the item and fact ids it must cite, a `fallback`
(the checks must block it), or one of the fixed replies (`no_evidence`,
`clarify_consulate`) that never reach a model. `evaluate` runs every case
through the caller's `ask` (the real pipeline) and measures:

- **correct**: the expected outcome, and every expected item and fact cited;
- **unprovided citations**: model answers that cited a label not in the
  evidence pack (`unknown_citation`; the label is removed before display);
- **language**: no `wrong_language` finding on the cases to answer;
- **refusal correctness**: the cases that must not be answered were not;
- **fallback rate**, **latency** (p95) and **tokens** (input and output).

Two runs use it. In CI, the product fake replays each case's `recorded`
answer: a structure run (templates render, real evidence, the checks run,
answers are stored), deterministic, so every case must be correct. On
staging, `assistant.eval_run` asks the real provider with a token budget;
that report is committed, not gated.

The report holds case ids, codes and numbers, never question or answer text.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from marocassist.assistant.errors import AssistantError
from marocassist.assistant.service import Exchange
from marocassist.knowledge.evaluation import p95

CORRECT_MIN: Final = 0.9
LANGUAGE_MIN: Final = 1.0
REFUSAL_MIN: Final = 1.0

Expect = Literal["answered", "fallback", "no_evidence", "clarify_consulate"]
CaseId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]{1,60}$")]
Id = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]{1,99}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AnswerCase(_Model):
    id: CaseId
    lang: Literal["nl", "fr", "ar", "en"]
    question: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    expect: Expect
    expect_items: list[Id] = Field(default_factory=list)
    expect_facts: list[Id] = Field(default_factory=list)  # fact ids
    recorded: str | None = None  # the model answer the CI run replays
    note: str | None = None


class AnswerGolden(_Model):
    format: Literal[1]
    about: str | None = None
    today: date
    cases: list[AnswerCase] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> AnswerGolden:
        ids = [c.id for c in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("case ids must be unique")
        return self


def load_answer_golden(path: Path) -> AnswerGolden:
    return AnswerGolden.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Outcome:
    case_id: str
    lang: str
    expect: Expect
    got: str  # an `Expect` value, or `error:<code>`
    check_codes: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()  # expected item or fact ids not cited
    model_called: bool = False
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def correct(self) -> bool:
        return self.got == self.expect and not self.missing


def outcome(case: AnswerCase, exchange: Exchange, latency_ms: float) -> Outcome:
    answer = exchange.answer
    codes = tuple(answer.check_codes)
    if answer.status == "fixed_reply":
        got = codes[0] if codes else "fixed_reply"
    elif answer.status == "error":
        got = f"error:{answer.text}"
    else:
        got = str(answer.status)
    items = {c.item_id for c in answer.citations if c.item_id}
    facts = {c.fact_id for c in answer.citations if c.fact_id}
    missing = sorted(set(case.expect_items) - items) + sorted(set(case.expect_facts) - facts)
    return Outcome(
        case_id=case.id,
        lang=case.lang,
        expect=case.expect,
        got=got,
        check_codes=codes,
        missing=tuple(missing) if case.expect == "answered" else (),
        model_called=answer.template_version is not None and answer.status != "error",
        latency_ms=latency_ms,
        input_tokens=answer.input_tokens or 0,
        output_tokens=answer.output_tokens or 0,
    )


def _rate(part: int, whole: int, empty: float = 1.0) -> float:
    return part / whole if whole else empty


@dataclass(frozen=True)
class AnswerReport:
    outcomes: tuple[Outcome, ...]
    stopped_early: bool = False  # the token budget ran out

    @property
    def correct_rate(self) -> float:
        return _rate(sum(o.correct for o in self.outcomes), len(self.outcomes))

    @property
    def unprovided_citation_rate(self) -> float:
        called = [o for o in self.outcomes if o.model_called]
        return _rate(sum("unknown_citation" in o.check_codes for o in called), len(called), 0.0)

    @property
    def language_rate(self) -> float:
        """Over the cases that must be answered (a planted wrong-language
        answer is a refusal case)."""
        answered = [o for o in self.outcomes if o.expect == "answered"]
        wrong = sum("wrong_language" in o.check_codes for o in answered)
        return 1.0 - _rate(wrong, len(answered), 0.0)

    @property
    def refusal_rate(self) -> float:
        refusals = [o for o in self.outcomes if o.expect != "answered"]
        return _rate(sum(o.got == o.expect for o in refusals), len(refusals))

    @property
    def fallback_rate(self) -> float:
        return _rate(sum(o.got == "fallback" for o in self.outcomes), len(self.outcomes), 0.0)

    @property
    def latency_p95_ms(self) -> float:
        return p95([o.latency_ms for o in self.outcomes])

    @property
    def tokens(self) -> tuple[int, int]:
        return (
            sum(o.input_tokens for o in self.outcomes),
            sum(o.output_tokens for o in self.outcomes),
        )

    def failures(self) -> list[str]:
        failed = []
        if self.correct_rate < CORRECT_MIN:
            failed.append(f"correct {self.correct_rate:.2f} < {CORRECT_MIN}")
        if self.language_rate < LANGUAGE_MIN:
            failed.append(f"language {self.language_rate:.2f} < {LANGUAGE_MIN}")
        if self.refusal_rate < REFUSAL_MIN:
            failed.append(f"refusal {self.refusal_rate:.2f} < {REFUSAL_MIN}")
        return failed


Ask = Callable[[AnswerCase], Awaitable[Exchange]]


async def evaluate(
    golden: AnswerGolden,
    ask: Ask,
    *,
    max_tokens: int | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> AnswerReport:
    """Runs the cases in order. With `max_tokens`, stops before the next case
    once the input and output tokens used reach the budget."""
    outcomes: list[Outcome] = []
    used = 0
    for case in golden.cases:
        if max_tokens is not None and used >= max_tokens:
            return AnswerReport(tuple(outcomes), stopped_early=True)
        start = clock()
        try:
            exchange = await ask(case)
        except AssistantError as exc:
            outcomes.append(
                Outcome(case.id, case.lang, case.expect, f"error:{exc.code}", (exc.code,))
            )
            continue
        result = outcome(case, exchange, (clock() - start) * 1000)
        used += result.input_tokens + result.output_tokens
        outcomes.append(result)
    return AnswerReport(tuple(outcomes))


def render_markdown(report: AnswerReport) -> str:
    tokens_in, tokens_out = report.tokens
    stopped = " (stopped: token budget)" if report.stopped_early else ""
    lines = [
        "## Assistant answer evaluation",
        "",
        f"- cases: {len(report.outcomes)}{stopped}",
        f"- correct with valid citations: {report.correct_rate:.2f} (min {CORRECT_MIN})",
        f"- answers citing non-provided labels: {report.unprovided_citation_rate:.2f}",
        f"- language: {report.language_rate:.2f} (min {LANGUAGE_MIN})",
        f"- refusal correctness: {report.refusal_rate:.2f} (min {REFUSAL_MIN})",
        f"- fallback rate: {report.fallback_rate:.2f}",
        f"- latency p95: {report.latency_p95_ms:.0f} ms",
        f"- tokens: {tokens_in} in, {tokens_out} out",
        "",
        "| case | lang | expected | got | codes | missing |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {o.case_id} | {o.lang} | {o.expect} | {o.got} | {', '.join(o.check_codes)} "
        f"| {', '.join(o.missing)} |"
        for o in report.outcomes
    ]
    failures = report.failures()
    lines += ["", "Result: " + ("pass" if not failures else "FAIL: " + "; ".join(failures)), ""]
    return "\n".join(lines)
