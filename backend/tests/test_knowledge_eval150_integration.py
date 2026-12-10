"""KB-1b: the 150-question evaluation against the extended fixture corpus
(Phase 3 evaluation fixtures plus the synthetic overlay; test data only).

The floors below are the KB-3.5 targets and the KB-3 part 2 targets
(out of scope 7/7, Darija on the held-out set; see
docs/knowledge/KB3_PART2_RESULTS.md). They guard against regressions; they
are not a claim of quality on real content. Set KNOWLEDGE_EVAL150_REPORT
to a path to keep the full report as JSON."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine

from knowledge_eval_150 import Row, load, report, run, run_holdout, run_scope
from knowledge_eval_corpus import build_corpus

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def _migrated() -> None:
    from marocassist.migrate import migrate

    migrate()


@pytest.fixture(scope="module")
def admin() -> Iterator[Engine]:
    engine = sa.create_engine(os.environ["MIGRATIONS_DATABASE_URL"])
    yield engine
    engine.dispose()


def _clear(admin: Engine) -> None:
    from marocassist.knowledge.loader import WRITE_ORDER

    with admin.begin() as conn:
        for table in reversed(WRITE_ORDER):
            conn.execute(sa.text(f"DELETE FROM marocassist.{table}"))  # noqa: S608
        conn.execute(
            sa.text(
                "DELETE FROM marocassist.knowledge_publications"
                " WHERE content_version LIKE 'sha256:%'"
            )
        )


@pytest.fixture(scope="module")
def runs(
    admin: Engine, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[tuple[list[Row], dict[str, dict]]]:
    from saas_os.core.identity import get_or_create_user_for_external_identity
    from saas_os.infra.db import build_engine, build_session_factory, get_migrations_database_config

    from marocassist.accounts.provisioning import ensure_personal_workspace
    from marocassist.knowledge import catalogue
    from marocassist.knowledge.loader import check, publish

    golden = load()
    root = build_corpus(tmp_path_factory.mktemp("kb1b") / "corpus")
    items: dict[str, list[str]] = {}
    withdrawn: set[str] = set()
    for path in (root / "items").glob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        items[doc["item_id"]] = doc.get("consulate_scope") or []
        if doc["status"] == "withdrawn":
            withdrawn.add(doc["item_id"])
    _clear(admin)
    user = get_or_create_user_for_external_identity(
        "http://zitadel.localhost:8081", f"test-eval150-{uuid.uuid4().hex}"
    )
    tenant_id, _created = ensure_personal_workspace(user.id)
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
        yield rows, extra
    finally:
        engine.dispose()
        _clear(admin)


def test_the_150_questions_are_unchanged_and_complete() -> None:
    golden = load()
    assert len(golden.cases) == 150
    assert len({c.id for c in golden.cases}) == 150
    counts = {lang: sum(c.lang == lang for c in golden.cases) for lang in ("nl", "fr", "ar", "ary")}
    assert counts == {"nl": 40, "fr": 36, "ar": 36, "ary": 38}


@pytest.fixture(scope="module")
def rows(runs: tuple[list[Row], dict[str, dict]]) -> list[Row]:
    return runs[0]


def test_the_150_question_evaluation(rows: list[Row]) -> None:
    result = report(rows)
    target = os.environ.get("KNOWLEDGE_EVAL150_REPORT")
    if target:
        Path(target).write_text(
            json.dumps(
                {"report": result, "rows": [asdict(r) for r in rows]}, ensure_ascii=False, indent=1
            ),
            encoding="utf-8",
        )
    overall = result["groups"]["all"]
    assert overall["measurable"] == 143
    assert overall["recall_at_6"] >= 0.90
    assert overall["precision_at_6"] >= 0.70
    # KB-3 2b (M-K5): an item that only mentions what was asked is a weak
    # suggestion, not a direct match (0.65 before migration 0004).
    assert overall["direct_precision_at_6"] >= 0.75
    nl12 = next(r for r in rows if r.id == "nl-12")
    assert nl12.direct_ids == ["fixture.eval.consular-card"]
    # Never presented as an answer: withdrawn items, results without a
    # source card, items of another consulate than the one named.
    assert overall["withdrawn"] == 0
    assert overall["sources_missing"] == 0
    assert result["groups"]["consulate named, explicit filter"]["wrong_consulate"] == 0
    assert result["groups"]["consulate named, no filter"]["wrong_consulate"] == 0
    assert result["consulate_detected"] == result["consulate_questions"]
    # Out of scope: never a direct match, at most three weak suggestions;
    # the Dutch passport at the municipality (nl-39) is flagged as such.
    out_of_scope = [r for r in rows if r.cls == "out_of_scope"]
    assert all(r.match != "direct" and len(r.ids) <= 3 for r in out_of_scope)
    assert {r.id for r in out_of_scope if r.match == "out_of_scope"} == {"nl-39"}
    assert all(not r.ids for r in out_of_scope if r.match == "out_of_scope")


def test_dutch_and_moroccan_documents_are_not_confused(
    runs: tuple[list[Row], dict[str, dict]],
) -> None:
    """KB-3.6 / KB-3.8: the adversarial set. No question about a Dutch
    document, the municipality, or nothing consular gets a direct answer;
    the Moroccan controls still do. c-04 (an apostille on a Dutch birth
    certificate for Morocco) is a known miss: the apostille item does not
    mention a birth certificate, so it is only a suggestion."""
    scope = runs[1]["scope_adversarial"]
    assert scope["wrong_direct"] == []
    assert {f["id"] for f in scope["failures"]} <= {"c-04"}


def test_darija_on_the_held_out_set(runs: tuple[list[Row], dict[str, dict]]) -> None:
    """KB-3.7: recall@6 of the held-out Darija questions (frozen before the
    change; see the fixture's `about`)."""
    holdout = runs[1]["darija_holdout"]
    assert holdout["recall_all"] >= 0.90
    assert holdout["recall_arabic"] >= 0.90


def test_weak_suggestions_are_never_evidence(rows: list[Row]) -> None:
    """KB-3: the assistant's evidence pack holds direct matches only, and a
    consulate named in the question scopes its facts and items."""
    from marocassist.knowledge.evidence import build_evidence

    today = load().today
    assert rows  # the corpus is published for the duration of the module
    unrelated = build_evidence("visa Schengen pour les Pays-Bas", lang="fr", today=today)
    assert not unrelated.sources
    dutch = build_evidence("nederlands paspoort verlengen", lang="nl", today=today)
    assert not dutch.sources
    municipal = build_evidence("geboorteaangifte bij de gemeente", lang="nl", today=today)
    assert not municipal.sources
    direct = build_evidence("paspoort verlengen", lang="nl", today=today)
    assert direct.sources[0].item_id == "fixture.eval.passport-renewal"
    named = build_evidence("adres consulaat amsterdam", lang="nl", today=today)
    ids = {s.item_id for s in named.sources}
    assert "fixture.eval.consulate-amsterdam" in ids
    assert not ids & {
        "fixture.eval.consulate-visit",
        "fixture.eval.consulate-utrecht",
        "fixture.eval.consulate-den-bosch",
    }
