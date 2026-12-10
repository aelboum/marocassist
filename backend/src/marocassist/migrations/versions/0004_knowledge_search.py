"""knowledge search: grouped queries, exact term seeds, topic keys, trigram fallback (KB-3 2b)

Revision ID: 0004_marocassist_search
Revises: 0003_marocassist_knowledge
Create Date: 2026-12-10 00:00:00.000000

Design: docs/knowledge/KB3_SEARCH_QUALITY.md section 7 and
docs/knowledge/KB3_PART2_RESULTS.md section 6 (proposals M-K1, M-K2, M-K4,
M-K5). Number agreed with the Phase 4 branch on 2026-12-10: the assistant
migration becomes 0005.

Only functions change; no table, column, index or grant on a table.

- M-K2 `knowledge_search(p_terms, p_groups, p_clauses, ...)` replaces the
  `websearch_to_tsquery` version. The query arrives as three parallel
  arrays: term i is an alternative of group `p_groups[i]` in clause
  `p_clauses[i]`. A chunk matches when, for one clause, every group of that
  clause matches through one of its alternatives. The tsquery is built
  with tsquery operators (`||`, `&&`) from `phraseto_tsquery` of each term,
  so no text of the caller is ever parsed as tsquery syntax (security
  review T-5) and no clause has to be written out as a disjunctive normal
  form. More than MAX_QUERY_TERMS terms, or arrays of different lengths,
  match nothing: cutting a clause short would silently drop a required
  group. The result has one more column, `topic_keys`: the item's topic
  keys that are also a canonical key of a term (M-K5), so the caller can
  check that an item is *about* what the query asks and not only mentions
  it.
- M-K1 `knowledge_expand_terms` returns, per query word, the canonical key
  of every term that seeds it and whether the seed was exact. A word with an
  exact seed gets no trigram seed, so a word that is itself a term no
  longer also joins its near-spellings. The proposal raised the trigram
  threshold to 0.5; measured, that removes true variants and keeps the
  false join it was meant to stop (`al-basbor`/`basbor` 0.45,
  `wakala`/`wkala` 0.44, `kefala`/`kafala` 0.40, but
  `nationale`/`nationalite` 0.57), so it stays 0.4 (KB-3 2b results).
  The check of M-K5 is what keeps a false join from becoming a wrong
  direct answer. One row per seed with a NULL `term`
  says which words are domain terms, independent of the languages; the
  other rows are the expansions in the query languages or Darija.
- M-K4 `knowledge_search_fuzzy`: word similarity of the query words against
  the item titles and keywords (`match_text`, trigram index of 0003), for
  typos when full-text search finds nothing (P3-R7). The caller only uses
  its hits as weak suggestions.

Downgrade restores the two 0003 functions from that revision's own builders.
"""

import importlib.util
import os
import re
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from alembic import op

revision: str = "0004_marocassist_search"
down_revision: str | Sequence[str] | None = "0003_marocassist_knowledge"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "marocassist"
_DEFAULT_APP_ROLE = "saas_os_app"

# Caps enforced in SQL (security review T-6).
MAX_QUERY_TERMS = 256
MAX_TERM_CHARS = 120
MAX_RESULTS = 6
MAX_CHUNKS_PER_ITEM = 2
MAX_EXPANSION_WORDS = 12
MAX_EXPANSIONS = 64
EXACT_SEED_MIN_CHARS = 2
TRIGRAM_SEED_MIN_CHARS = 4
TRIGRAM_SEED_SIMILARITY = 0.4
MAX_FUZZY_WORDS = 6
FUZZY_MIN_CHARS = 5
FUZZY_WORD_SIMILARITY = 0.6

OLD_SEARCH_SIGNATURE = "text, text[], text, text, text[], integer"
SEARCH_SIGNATURE = "text[], integer[], integer[], text[], text, text, text[], integer"
EXPAND_SIGNATURE = "text[], text[]"
FUZZY_SIGNATURE = "text[], text[], text, text, text[], integer"
AGGREGATES: tuple[str, ...] = ("kn_tsq_any(tsquery)", "kn_tsq_all(tsquery)")

_RESULT_COLUMNS = """
        item_id text,
        lang text,
        ordinal integer,
        heading text,
        kind text,
        status text,
        review_due_at date,
        source_rank integer,
        rank real,
        body text,
        topic_keys text[]
"""


def _app_role() -> str:
    role = os.environ.get("APP_DB_USER", _DEFAULT_APP_ROLE)
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", role):
        raise ValueError("APP_DB_USER must be a plain SQL identifier")
    return role


def _aggregates() -> list[str]:
    """OR and AND over tsqueries. `tsquery_or` and `tsquery_and` are the
    functions behind the `||` and `&&` operators; an empty tsquery (only
    stop words) drops out of either, as in websearch_to_tsquery."""
    s = _SCHEMA
    return [
        f"""
        CREATE AGGREGATE {s}.kn_tsq_any(tsquery) (
            SFUNC = pg_catalog.tsquery_or, STYPE = tsquery,
            COMBINEFUNC = pg_catalog.tsquery_or, PARALLEL = SAFE
        )
        """,
        f"""
        CREATE AGGREGATE {s}.kn_tsq_all(tsquery) (
            SFUNC = pg_catalog.tsquery_and, STYPE = tsquery,
            COMBINEFUNC = pg_catalog.tsquery_and, PARALLEL = SAFE
        )
        """,
    ]


def _source_rank(item: str) -> str:
    s = _SCHEMA
    return f"""coalesce((
                SELECT pg_catalog.min(CASE
                    WHEN src.source_type IN ('official', 'consulate') THEN 1
                    WHEN src.source_type = 'government' THEN 2
                    ELSE 3 END)
                FROM {s}.knowledge_citations ci
                JOIN {s}.knowledge_sources src ON src.source_id = ci.source_id
                WHERE ci.item_id = {item}
            ), 3)"""


def _term_topics(item: str) -> str:
    """The item's topic keys that are a canonical key of some term."""
    s = _SCHEMA
    return f"""ARRAY(
                SELECT k FROM pg_catalog.unnest({item}.topic_keys) AS k
                WHERE EXISTS (
                    SELECT 1 FROM {s}.knowledge_terms kt WHERE kt.canonical_key = k)
                ORDER BY k)"""


def _filters(item: str, text: str, lang: str) -> str:
    """Publication, language, country, consulate and kind filters (as 0003)."""
    return f"""{lang} = ANY (p_langs)
              AND {text}.lang_status = 'published'
              AND {item}.status IN ('published', 'expired')
              AND p_country = ANY ({item}.country_scope)
              AND (p_consulate IS NULL
                   OR pg_catalog.cardinality({item}.consulate_scope) = 0
                   OR p_consulate = ANY ({item}.consulate_scope))
              AND (p_kinds IS NULL OR {item}.kind = ANY (p_kinds))"""


def _status(item: str) -> str:
    return f"""CASE WHEN {item}.status = 'published' AND {item}.review_due_at < CURRENT_DATE
                     THEN 'expired' ELSE {item}.status END"""


def _search_function() -> str:
    s = _SCHEMA
    return f"""
    CREATE FUNCTION {s}.knowledge_search(
        p_terms text[],
        p_groups integer[],
        p_clauses integer[],
        p_langs text[],
        p_country text,
        p_consulate text DEFAULT NULL,
        p_kinds text[] DEFAULT NULL,
        p_limit integer DEFAULT {MAX_RESULTS}
    )
    RETURNS TABLE ({_RESULT_COLUMNS})
    LANGUAGE sql STABLE PARALLEL SAFE
    SET search_path = pg_catalog
    AS $fn$
        WITH input AS (
            SELECT {s}.kn_normalise(pg_catalog.left(u.term, {MAX_TERM_CHARS})) AS term,
                   u.grp, u.clause
            FROM unnest(p_terms, p_groups, p_clauses) AS u(term, grp, clause)
            WHERE pg_catalog.cardinality(p_terms) <= {MAX_QUERY_TERMS}
              AND pg_catalog.cardinality(p_groups) = pg_catalog.cardinality(p_terms)
              AND pg_catalog.cardinality(p_clauses) = pg_catalog.cardinality(p_terms)
              AND u.term IS NOT NULL AND u.grp IS NOT NULL AND u.clause IS NOT NULL
        ),
        alternatives AS (
            SELECT l.lang, i.clause, i.grp,
                   pg_catalog.phraseto_tsquery({s}.kn_config(l.lang), i.term) AS tq,
                   pg_catalog.phraseto_tsquery('pg_catalog.simple', i.term) AS sq
            FROM input i
            CROSS JOIN (SELECT DISTINCT x AS lang FROM pg_catalog.unnest(p_langs) AS x) l
        ),
        grouped AS (
            SELECT a.lang, a.clause, {s}.kn_tsq_any(a.tq) AS tq, {s}.kn_tsq_any(a.sq) AS sq
            FROM alternatives a
            GROUP BY a.lang, a.clause, a.grp
        ),
        clauses AS (
            SELECT g.lang, {s}.kn_tsq_all(g.tq) AS tq, {s}.kn_tsq_all(g.sq) AS sq
            FROM grouped g
            GROUP BY g.lang, g.clause
        ),
        q AS (
            SELECT c.lang, {s}.kn_tsq_any(c.tq) AS tq, {s}.kn_tsq_any(c.sq) AS sq
            FROM clauses c
            GROUP BY c.lang
        ),
        candidates AS (
            SELECT
                c.item_id, c.lang, c.ordinal, c.heading, c.body, i.kind,
                {_status("i")} AS status,
                i.review_due_at,
                {_term_topics("i")} AS topic_keys,
                c.tsv, c.tsv_simple,
                pg_catalog.to_tsvector({s}.kn_config(c.lang), t.match_text) AS title_tsv,
                pg_catalog.to_tsvector('pg_catalog.simple', t.match_text) AS title_simple,
                q.tq, q.sq
            FROM {s}.knowledge_chunks c
            JOIN {s}.knowledge_item_texts t ON t.item_id = c.item_id AND t.lang = c.lang
            JOIN {s}.knowledge_items i ON i.item_id = c.item_id
            JOIN q ON q.lang = c.lang
            WHERE pg_catalog.numnode(q.tq) > 0
              AND pg_catalog.numnode(q.sq) > 0
              AND {_filters("i", "t", "c.lang")}
        ),
        hits AS (
            SELECT x.item_id, x.lang, x.ordinal, x.heading, x.body, x.kind, x.status,
                   x.review_due_at, x.topic_keys,
                   (pg_catalog.ts_rank_cd(x.tsv, x.tq)
                    + 0.5 * pg_catalog.ts_rank_cd(x.tsv_simple, x.sq))::real AS chunk_rank,
                   (pg_catalog.ts_rank_cd(x.title_tsv, x.tq)
                    + 0.5 * pg_catalog.ts_rank_cd(x.title_simple, x.sq))::real AS title_rank
            FROM candidates x
            WHERE x.tsv @@ x.tq OR x.tsv_simple @@ x.sq
               OR x.title_tsv @@ x.tq OR x.title_simple @@ x.sq
        ),
        ranked AS (
            SELECT h.*,
                   {_source_rank("h.item_id")} AS source_rank,
                   ((h.chunk_rank + h.title_rank)
                    * CASE WHEN h.status = 'published' THEN 1.0 ELSE 0.5 END)::real
                       AS weighted_rank,
                   pg_catalog.row_number() OVER (
                       PARTITION BY h.item_id
                       ORDER BY h.chunk_rank DESC, h.lang, h.ordinal) AS per_item
            FROM hits h
        )
        SELECT r.item_id, r.lang, r.ordinal, r.heading, r.kind, r.status,
               r.review_due_at, r.source_rank, r.weighted_rank, r.body, r.topic_keys
        FROM ranked r
        WHERE r.per_item <= {MAX_CHUNKS_PER_ITEM}
        ORDER BY r.weighted_rank DESC, r.item_id, r.lang, r.ordinal
        LIMIT least(greatest(coalesce(p_limit, 1), 1), {MAX_RESULTS})
    $fn$
    """


def _expand_terms_function() -> str:
    s = _SCHEMA
    return f"""
    CREATE FUNCTION {s}.knowledge_expand_terms(p_words text[], p_langs text[])
    RETURNS TABLE (word text, canonical_key text, exact boolean, term text)
    LANGUAGE sql STABLE PARALLEL SAFE
    SET search_path = pg_catalog
    AS $fn$
        WITH w AS (
            SELECT DISTINCT x AS word, {s}.kn_normalise(x) AS norm
            FROM pg_catalog.unnest(p_words[1:{MAX_EXPANSION_WORDS}]) AS x
            WHERE pg_catalog.length(x) BETWEEN {EXACT_SEED_MIN_CHARS} AND 60
        ),
        exact AS (
            SELECT DISTINCT w.word, w.norm, t.canonical_key
            FROM w
            JOIN {s}.knowledge_terms t ON t.normalised = w.norm
        ),
        fuzzy AS (
            SELECT DISTINCT w.word, w.norm, t.canonical_key
            FROM w
            JOIN {s}.knowledge_terms t
              ON pg_catalog.length(w.norm) >= {TRIGRAM_SEED_MIN_CHARS}
             AND public.similarity(t.normalised, w.norm) >= {TRIGRAM_SEED_SIMILARITY}
            WHERE NOT EXISTS (SELECT 1 FROM exact e WHERE e.word = w.word)
        ),
        seeds AS (
            SELECT e.word, e.norm, e.canonical_key, true AS exact FROM exact e
            UNION ALL
            SELECT f.word, f.norm, f.canonical_key, false FROM fuzzy f
        ),
        rows AS (
            SELECT e.word, e.canonical_key, e.exact, NULL::text AS term, 0 AS part
            FROM seeds e
            UNION
            SELECT e.word, e.canonical_key, e.exact, t.normalised, 1
            FROM seeds e
            JOIN {s}.knowledge_terms t ON t.canonical_key = e.canonical_key
            WHERE (t.lang = ANY (p_langs) OR t.lang = 'ary')
              AND t.normalised <> e.norm
        )
        SELECT r.word, r.canonical_key, r.exact, r.term
        FROM rows r
        ORDER BY r.part, r.word, r.canonical_key, r.term
        LIMIT {MAX_EXPANSIONS + MAX_EXPANSION_WORDS * 4}
    $fn$
    """


def _fuzzy_function() -> str:
    """One chunk (the first) per item text whose title or keywords contain
    a word similar to a query word of at least FUZZY_MIN_CHARS characters.
    `word_similarity` is computed explicitly, so the result does not depend
    on the session's `pg_trgm` thresholds."""
    s = _SCHEMA
    return f"""
    CREATE FUNCTION {s}.knowledge_search_fuzzy(
        p_words text[],
        p_langs text[],
        p_country text,
        p_consulate text DEFAULT NULL,
        p_kinds text[] DEFAULT NULL,
        p_limit integer DEFAULT {MAX_RESULTS}
    )
    RETURNS TABLE ({_RESULT_COLUMNS})
    LANGUAGE sql STABLE PARALLEL SAFE
    SET search_path = pg_catalog
    AS $fn$
        WITH w AS (
            SELECT DISTINCT {s}.kn_normalise(x) AS norm
            FROM pg_catalog.unnest(p_words[1:{MAX_FUZZY_WORDS}]) AS x
            WHERE pg_catalog.length(x) BETWEEN {FUZZY_MIN_CHARS} AND 60
        ),
        matched AS (
            SELECT t.item_id, t.lang,
                   pg_catalog.max(public.word_similarity(w.norm, t.match_text))::real AS rank
            FROM {s}.knowledge_item_texts t
            JOIN {s}.knowledge_items i ON i.item_id = t.item_id
            CROSS JOIN w
            WHERE public.word_similarity(w.norm, t.match_text) >= {FUZZY_WORD_SIMILARITY}
              AND {_filters("i", "t", "t.lang")}
            GROUP BY t.item_id, t.lang
        ),
        best AS (
            SELECT DISTINCT ON (m.item_id) m.item_id, m.lang, m.rank
            FROM matched m
            ORDER BY m.item_id, m.rank DESC, m.lang
        )
        SELECT c.item_id, c.lang, c.ordinal, c.heading, i.kind,
               {_status("i")} AS status,
               i.review_due_at,
               {_source_rank("c.item_id")} AS source_rank,
               b.rank,
               c.body,
               {_term_topics("i")} AS topic_keys
        FROM best b
        JOIN {s}.knowledge_items i ON i.item_id = b.item_id
        JOIN LATERAL (
            SELECT k.* FROM {s}.knowledge_chunks k
            WHERE k.item_id = b.item_id AND k.lang = b.lang
            ORDER BY k.ordinal
            LIMIT 1
        ) c ON true
        ORDER BY b.rank DESC, c.item_id
        LIMIT least(greatest(coalesce(p_limit, 1), 1), {MAX_RESULTS})
    $fn$
    """


def _grant(signature: str, app_role: str) -> None:
    function = f"{_SCHEMA}.{signature}"
    op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION {function} TO "{app_role}"')


def _revision_0003() -> ModuleType:
    path = Path(__file__).with_name("0003_knowledge.py")
    spec = importlib.util.spec_from_file_location("marocassist_migration_0003", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def upgrade() -> None:
    app_role = _app_role()
    s = _SCHEMA
    op.execute(f"DROP FUNCTION {s}.knowledge_search({OLD_SEARCH_SIGNATURE})")
    op.execute(f"DROP FUNCTION {s}.knowledge_expand_terms({EXPAND_SIGNATURE})")
    for statement in _aggregates():
        op.execute(statement)
    op.execute(_search_function())
    op.execute(_expand_terms_function())
    op.execute(_fuzzy_function())
    for signature in (
        f"knowledge_search({SEARCH_SIGNATURE})",
        f"knowledge_expand_terms({EXPAND_SIGNATURE})",
        f"knowledge_search_fuzzy({FUZZY_SIGNATURE})",
    ):
        _grant(signature, app_role)


def downgrade() -> None:
    app_role = _app_role()
    s = _SCHEMA
    old = _revision_0003()
    op.execute(f"DROP FUNCTION IF EXISTS {s}.knowledge_search_fuzzy({FUZZY_SIGNATURE})")
    op.execute(f"DROP FUNCTION IF EXISTS {s}.knowledge_search({SEARCH_SIGNATURE})")
    op.execute(f"DROP FUNCTION IF EXISTS {s}.knowledge_expand_terms({EXPAND_SIGNATURE})")
    for aggregate in AGGREGATES:
        op.execute(f"DROP AGGREGATE IF EXISTS {s}.{aggregate}")
    op.execute(old._search_function())
    op.execute(old._expand_terms_function())
    for signature in (
        f"knowledge_search({OLD_SEARCH_SIGNATURE})",
        f"knowledge_expand_terms({EXPAND_SIGNATURE})",
    ):
        _grant(signature, app_role)
