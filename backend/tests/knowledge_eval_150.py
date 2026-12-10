"""KB-1b: the 150-question search evaluation.

Runs every question of tests/fixtures/knowledge/golden_150.json through
`catalogue.search` (the same path as the API) against a published fixture
corpus, and computes the metrics of docs/knowledge/SEARCH_EVALUATION_PLAN.md.
Used by test_knowledge_eval150_integration.py and runnable on its own to
write a report (local test database only; it deletes and restores nothing
but the knowledge tables, exactly like the integration tests):

    uv run python -m tests.knowledge_eval_150 extended out.json
    uv run python -m tests.knowledge_eval_150 base out.json

`base` is the Phase 3 corpus (tests/fixtures/knowledge/eval), so its numbers
compare with the KB-1 baseline; `extended` adds the synthetic overlay
(tests/knowledge_eval_corpus.py).

Definitions (per question; a question counts once per run):
- measurable: every expected service has at least one item in the corpus;
  partly measurable: some have; no_data: none has; out_of_scope: "none".
- hit (Recall@6): some expected item is among the first six distinct items.
- all_hit: every expected service has an item among the first six.
- P@6: relevant distinct items / distinct items returned (0 when empty).
- direct P@6: the same over direct (non-partial) results only.
- MRR: 1 / rank of the first relevant item.
- wrong consulate: a returned item scoped to another consulate than the one
  the question names.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "knowledge"
GOLDEN_150 = FIXTURES / "golden_150.json"
TOP = 6


@dataclass(frozen=True)
class Case:
    id: str
    lang: str
    script: str
    ui_lang: str
    query: str
    services: tuple[str, ...]
    consulate: str | None
    types: tuple[str, ...]


@dataclass(frozen=True)
class Golden:
    today: date
    item_services: dict[str, tuple[str, ...]]
    consulate_items: dict[str, str]
    cases: tuple[Case, ...]


def load(path: Path = GOLDEN_150) -> Golden:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = tuple(
        Case(
            id=c["id"],
            lang=c["lang"],
            script=c["script"],
            ui_lang=c["ui_lang"],
            query=c["query"],
            services=tuple(c["services"]),
            consulate=c["consulate"],
            types=tuple(c["types"]),
        )
        for c in raw["cases"]
    )
    return Golden(
        today=date.fromisoformat(raw["today"]),
        item_services={k: tuple(v) for k, v in raw["item_services"].items()},
        consulate_items=dict(raw["consulate_items"]),
        cases=cases,
    )


def expected(case: Case, golden: Golden, corpus: set[str]) -> tuple[list[list[str]], str]:
    """Expected items per service (only those in `corpus`) and the class."""
    if case.services == ("none",):
        return [], "out_of_scope"
    groups: list[list[str]] = []
    missing = 0
    for service in case.services:
        if service == "consulate":
            item = golden.consulate_items.get(case.consulate or "")
            items = [item] if item else []
        else:
            items = list(golden.item_services.get(service, ()))
        items = [i for i in items if i in corpus]
        if items:
            groups.append(items)
        else:
            missing += 1
    if not groups:
        return [], "no_data"
    return groups, "partly_measurable" if missing else "measurable"


@dataclass
class Row:
    id: str
    lang: str
    script: str
    ui: str
    filtered: bool
    services: list[str]
    consulate: str | None
    types: list[str]
    cls: str
    expected: list[list[str]]
    ids: list[str]
    direct_ids: list[str]
    match: str
    applied_consulate: str | None
    from_query: bool
    detected: str | None
    ms: float
    hit: bool = False
    all_hit: bool = False
    precision: float | None = None
    direct_precision: float | None = None
    rank: int | None = None
    wrong_consulate: list[str] = field(default_factory=list)
    withdrawn: list[str] = field(default_factory=list)
    sources_ok: bool = True


def score(row: Row, scope: dict[str, list[str]], withdrawn: set[str]) -> Row:
    relevant = {i for group in row.expected for i in group}
    rel = [i for i in row.ids if i in relevant]
    row.hit = bool(rel)
    row.all_hit = bool(row.expected) and all(any(i in row.ids for i in g) for g in row.expected)
    if relevant:
        row.precision = len(rel) / len(row.ids) if row.ids else 0.0
        direct_rel = [i for i in row.direct_ids if i in relevant]
        row.direct_precision = len(direct_rel) / len(row.direct_ids) if row.direct_ids else 0.0
        row.rank = next((n + 1 for n, i in enumerate(row.ids) if i in relevant), None)
    if row.consulate:
        row.wrong_consulate = [i for i in row.ids if scope.get(i) and row.consulate not in scope[i]]
    row.withdrawn = [i for i in row.ids if i in withdrawn]
    return row


def run(
    golden: Golden,
    *,
    corpus_items: dict[str, list[str]],
    withdrawn: set[str],
    search: Any,
) -> list[Row]:
    """`corpus_items` maps each item id to its consulate_scope; `search` is
    `catalogue.search`. Each question runs once with its own UI language and
    without a consulate filter; Latin-script Darija also with the French UI
    (both are realistic); a question that names a consulate also with that
    consulate as the explicit filter."""
    rows: list[Row] = []
    corpus = set(corpus_items)
    for case in golden.cases:
        groups, cls = expected(case, golden, corpus)
        uis = [case.ui_lang] + (["fr"] if case.lang == "ary" and case.script == "latin" else [])
        for ui in uis:
            for filtered in (False, True) if case.consulate else (False,):
                started = time.perf_counter()
                out = search(
                    case.query,
                    lang=ui,
                    consulate=case.consulate if filtered else None,
                    today=golden.today,
                )
                ms = (time.perf_counter() - started) * 1000
                ids = list(dict.fromkeys(r.item_id for r in out.results))[:TOP]
                direct = list(dict.fromkeys(r.item_id for r in out.results if not r.partial))
                row = Row(
                    id=case.id,
                    lang=case.lang,
                    script=case.script,
                    ui=ui,
                    filtered=filtered,
                    services=list(case.services),
                    consulate=case.consulate,
                    types=list(case.types),
                    cls=cls,
                    expected=groups,
                    ids=ids,
                    direct_ids=direct[:TOP],
                    # getattr: the same runner also measures the pre-KB-3 code,
                    # whose SearchOut has none of these fields.
                    match=getattr(out, "match", None) or _direct(out.results),
                    applied_consulate=getattr(out, "consulate", None),
                    from_query=getattr(out, "consulate_from_query", False),
                    detected=out.detected_lang,
                    ms=ms,
                    sources_ok=all(
                        r.sources and all(s.url for s in r.sources) for r in out.results
                    ),
                )
                rows.append(score(row, corpus_items, withdrawn))
    return rows


def _direct(results: Sequence[Any]) -> str:
    return "direct" if any(not r.partial for r in results) else "no_direct_match"


# --- Summaries ---------------------------------------------------------------------


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def summarise(rows: Iterable[Row]) -> dict[str, Any]:
    rows = list(rows)
    scored = [r for r in rows if r.cls in ("measurable", "partly_measurable")]
    oos = [r for r in rows if r.cls == "out_of_scope"]
    no_data = [r for r in rows if r.cls == "no_data"]
    return {
        "n": len(rows),
        "measurable": len(scored),
        "recall_at_6": _mean([float(r.hit) for r in scored]),
        "all_expected_at_6": _mean([float(r.all_hit) for r in scored]),
        "precision_at_6": _mean([r.precision or 0.0 for r in scored]),
        "direct_precision_at_6": _mean([r.direct_precision or 0.0 for r in scored]),
        "mrr": _mean([1 / r.rank if r.rank else 0.0 for r in scored]),
        "no_result": _mean([float(not r.ids) for r in scored]),
        "no_direct_match_on_measurable": _mean([float(r.match != "direct") for r in scored]),
        "out_of_scope": len(oos),
        # KB-3.6: "out_of_scope" is a stronger "no direct match".
        "out_of_scope_no_direct_match": sum(r.match != "direct" for r in oos),
        "out_of_scope_flagged": sum(r.match == "out_of_scope" for r in oos),
        "out_of_scope_with_any_result": sum(bool(r.ids) for r in oos),
        "no_data": len(no_data),
        "no_data_direct_match": sum(r.match == "direct" for r in no_data),
        "wrong_consulate": sum(bool(r.wrong_consulate) for r in rows),
        "withdrawn": sum(bool(r.withdrawn) for r in rows),
        "sources_missing": sum(not r.sources_ok for r in rows),
    }


def latency(rows: Sequence[Row]) -> dict[str, float]:
    ms = sorted(r.ms for r in rows)
    return {
        "p50": round(statistics.median(ms), 1),
        "p95": round(ms[max(0, int(len(ms) * 0.95) - 1)], 1),
        "max": round(ms[-1], 1),
    }


def report(rows: list[Row]) -> dict[str, Any]:
    primary = [
        r for r in rows if not r.filtered and r.ui == ("ar" if r.lang in ("ar", "ary") else r.lang)
    ]
    groups: dict[str, dict[str, Any]] = {"all": summarise(primary)}
    for lang in ("nl", "fr", "ar", "ary"):
        groups[f"lang {lang}"] = summarise(r for r in primary if r.lang == lang)
    groups["ary latin (ui ar)"] = summarise(
        r for r in primary if r.lang == "ary" and r.script == "latin"
    )
    groups["ary latin (ui fr)"] = summarise(
        r for r in rows if r.lang == "ary" and r.ui == "fr" and not r.filtered
    )
    groups["ary arabic"] = summarise(r for r in primary if r.lang == "ary" and r.script == "arabic")
    by_service: dict[str, list[Row]] = defaultdict(list)
    by_type: dict[str, list[Row]] = defaultdict(list)
    for r in primary:
        for s in r.services:
            by_service[s].append(r)
        for t in r.types:
            by_type[t].append(r)
    for s, rs in sorted(by_service.items()):
        groups[f"service {s}"] = summarise(rs)
    for t, rs in sorted(by_type.items()):
        groups[f"type {t}"] = summarise(rs)
    groups["multi-service (M)"] = summarise(r for r in primary if len(r.services) > 1)
    consulate_rows = [r for r in rows if r.consulate]
    groups["consulate named, no filter"] = summarise(r for r in consulate_rows if not r.filtered)
    groups["consulate named, explicit filter"] = summarise(r for r in consulate_rows if r.filtered)
    return {
        "groups": groups,
        "latency_ms": latency(rows),
        "consulate_detected": sum(
            r.from_query and r.applied_consulate == r.consulate
            for r in consulate_rows
            if not r.filtered
        ),
        "consulate_questions": sum(1 for r in consulate_rows if not r.filtered),
        "misses": [
            {"id": r.id, "ui": r.ui, "got": r.ids, "match": r.match}
            for r in primary
            if r.cls in ("measurable", "partly_measurable") and not r.hit
        ],
        "incomplete_multi": [
            {"id": r.id, "got": r.ids} for r in primary if len(r.expected) > 1 and not r.all_hit
        ],
        "out_of_scope_direct": [
            {"id": r.id, "got": r.ids}
            for r in primary
            if r.cls == "out_of_scope" and r.match == "direct"
        ],
        "no_data_direct": [
            {"id": r.id, "services": r.services, "got": r.direct_ids}
            for r in primary
            if r.cls == "no_data" and r.match == "direct"
        ],
    }


# --- KB-3 part 2: held-out Darija set and adversarial scope set ----------------------

HOLDOUT = FIXTURES / "darija_holdout.json"
SCOPE = FIXTURES / "scope_adversarial.json"


def run_holdout(golden: Golden, corpus: set[str], search: Any) -> dict[str, Any]:
    """Recall@6 of the held-out Darija questions, per script. Latin-script
    questions run with the Arabic and the French UI, Arabic-script ones with
    the Arabic UI (as in `run`)."""
    raw = json.loads(HOLDOUT.read_text(encoding="utf-8"))
    rows = []
    for case in raw["cases"]:
        items = {
            i for s in case["services"] for i in golden.item_services.get(s, ()) if i in corpus
        }
        for ui in ("ar", "fr") if case["script"] == "latin" else ("ar",):
            out = search(case["query"], lang=ui, today=golden.today)
            ids = list(dict.fromkeys(r.item_id for r in out.results))[:TOP]
            rows.append(
                {
                    "id": case["id"],
                    "script": case["script"],
                    "ui": ui,
                    "hit": any(i in items for i in ids),
                    "direct": getattr(out, "match", None) == "direct",
                    "got": ids,
                }
            )

    def recall(selected: list[dict[str, Any]]) -> float | None:
        return _mean([float(r["hit"]) for r in selected])

    return {
        "recall_all": recall([r for r in rows if r["ui"] == "ar"]),
        "recall_arabic": recall([r for r in rows if r["script"] == "arabic"]),
        "recall_latin_ui_ar": recall(
            [r for r in rows if r["script"] == "latin" and r["ui"] == "ar"]
        ),
        "recall_latin_ui_fr": recall(
            [r for r in rows if r["script"] == "latin" and r["ui"] == "fr"]
        ),
        "n": len(raw["cases"]),
        "misses": [r for r in rows if not r["hit"]],
    }


def run_scope(golden: Golden, corpus: set[str], search: Any) -> dict[str, Any]:
    """The adversarial scope questions: how many behave as expected."""
    raw = json.loads(SCOPE.read_text(encoding="utf-8"))
    rows = []
    for case in raw["cases"]:
        out = search(case["query"], lang=case["ui_lang"], today=golden.today)
        match = getattr(out, "match", None) or _direct(out.results)
        ids = list(dict.fromkeys(r.item_id for r in out.results))
        expect = case["expect"]
        if expect == "out_of_scope":
            ok = match == "out_of_scope" and not ids
        elif expect == "not_direct":
            ok = match != "direct"
        else:
            items = {
                i for s in case["services"] for i in golden.item_services.get(s, ()) if i in corpus
            }
            ok = match == "direct" and bool(ids) and ids[0] in items
        bad_consulate = case.get("not_consulate")
        if bad_consulate and getattr(out, "consulate", None) == bad_consulate:
            ok = False
        rows.append({"id": case["id"], "expect": expect, "match": match, "ok": ok, "got": ids})
    return {
        "n": len(rows),
        "ok": sum(r["ok"] for r in rows),
        "wrong_direct": [r for r in rows if r["expect"] != "direct" and r["match"] == "direct"],
        "failures": [r for r in rows if not r["ok"]],
    }


# --- Stand-alone runner (local test database only) ----------------------------------


def main(argv: list[str]) -> None:  # pragma: no cover - manual tool
    import os
    import tempfile
    import uuid

    import sqlalchemy as sa
    import tests.conftest  # noqa: F401  (test environment, never production)
    from saas_os.core.identity import get_or_create_user_for_external_identity
    from saas_os.infra.db import build_engine, build_session_factory, get_migrations_database_config
    from tests.knowledge_eval_corpus import BASE, build_corpus

    from marocassist.accounts.provisioning import ensure_personal_workspace
    from marocassist.knowledge import catalogue
    from marocassist.knowledge.loader import WRITE_ORDER, check, publish
    from marocassist.migrate import migrate

    which, out = argv
    golden = load()
    migrate()
    admin = sa.create_engine(os.environ["MIGRATIONS_DATABASE_URL"])

    def clear() -> None:
        with admin.begin() as conn:
            for table in reversed(WRITE_ORDER):
                conn.execute(sa.text(f"DELETE FROM marocassist.{table}"))  # noqa: S608
            conn.execute(
                sa.text(
                    "DELETE FROM marocassist.knowledge_publications"
                    " WHERE content_version LIKE 'sha256:%'"
                )
            )

    with tempfile.TemporaryDirectory() as tmp:
        root = BASE if which == "base" else build_corpus(Path(tmp) / "corpus")
        items = {}
        withdrawn = set()
        for path in (root / "items").glob("*.json"):
            doc = json.loads(path.read_text(encoding="utf-8"))
            items[doc["item_id"]] = doc.get("consulate_scope") or []
            if doc["status"] == "withdrawn":
                withdrawn.add(doc["item_id"])
        clear()
        user = get_or_create_user_for_external_identity(
            "http://zitadel.localhost:8081", f"test-eval-{uuid.uuid4().hex}"
        )
        tenant_id, _ = ensure_personal_workspace(user.id)
        engine = build_engine(get_migrations_database_config())
        try:
            publish(
                check(root, today=golden.today),
                tenant_id=tenant_id,
                session_factory=build_session_factory(engine),
            )
            rows = run(golden, corpus_items=items, withdrawn=withdrawn, search=catalogue.search)
            extra = {
                "darija_holdout": run_holdout(golden, set(items), catalogue.search),
                "scope_adversarial": run_scope(golden, set(items), catalogue.search),
            }
        finally:
            engine.dispose()
            clear()
            admin.dispose()
    Path(out).write_text(
        json.dumps(
            {
                "corpus": which,
                "report": report(rows),
                "extra": extra,
                "rows": [asdict(r) for r in rows],
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(json.dumps(report(rows)["groups"]["all"], indent=1))
    holdout, scope = extra["darija_holdout"], extra["scope_adversarial"]
    print(json.dumps({k: v for k, v in holdout.items() if k != "misses"}, indent=1))
    print(json.dumps({"scope_ok": scope["ok"], "scope_n": scope["n"]}))


if __name__ == "__main__":  # pragma: no cover
    main(sys.argv[1:])
