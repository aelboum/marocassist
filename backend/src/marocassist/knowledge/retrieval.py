"""Knowledge search pipeline (Phase 3 WP C; search architecture section 4):
prepare the query, expand terms, search, rerank.

1. `normalise.prepare`: cap and clean the query, detect its language, pick
   the languages to search (UI language first).
2. `fts.expand_terms`: synonyms, plurals and transliterations that share a
   canonical key with a query word.
3. `fts.search_chunks` with every *content* word required (KB-3: function
   words, generic domain words and a recognised consulate name are not
   required; see `normalise.strict_words`). When that finds nothing, every
   *domain term* of the query (a content word the term table knows) is
   required instead, or any of them when the question joins them ("paspoort
   en identiteitskaart"). Hits of these passes are direct matches.
4. Only when there is no direct match, a weak pass: at least one of two
   content words, or at least two of more (`normalise.build_weak_tsquery`);
   when the query names a consulate, also the items naming that consulate.
   Its hits are worth half, are marked partial, and at most
   MAX_WEAK_RESULTS are kept; the result is `no_direct_match`.
5. Rerank in Python: `rank x w_status x w_fresh x w_source`, at most two
   chunks per item and at most six chunks in all.

KB-3 part 2 (KB-3.6, KB-3.9):
- A question about a Dutch identity document, nationality, consulate or
  register (`normalise.jurisdiction` "foreign") is `out_of_scope`: no
  search, no hits. A question whose jurisdiction is not known ("uncertain":
  the municipality, or another Dutch document, and nothing Moroccan) gets
  no direct match: its hits are weak suggestions only.
- Evidence threshold: a direct match rests on at least two content words,
  or on a domain term (a word the term table knows), or on a consulate
  name. A match on one unknown word ("inschrijven") is a weak suggestion.
  A query of generic words only ("consulaat", "documenten") is not a
  direct match either.
- The weak pass also accepts any single domain term of the query.

KB-3 2b (migration 0004):
- Term lookup: exact seeds first, trigram seeds (similarity 0.4) only for a
  word without one (M-K1); the query is sent as groups, not as a tsquery
  string (M-K2).
- Mentions versus about (M-K5, D6): a strict hit on an item whose topic
  keys disagree with every domain term of the query only *mentions* what
  was asked ("bewijs van consulaire inschrijving" on the identity-card
  item, which lists that certificate as a document); it becomes a weak
  suggestion. See `about_query`.
- Typos (M-K4): when every pass finds nothing, the content words are
  compared by trigram word similarity with item titles and keywords; the
  hits are weak suggestions.

A consulate named in the query (Amsterdam, Rotterdam or Schiedam, Utrecht,
Den Bosch, in Latin or Arabic script) becomes the consulate filter and
overrides the one passed in, because the user asked about that consulate;
an ambiguous query (two consulates) or an unknown place sets no filter.

Expired items stay findable but are flagged and ranked lower; withdrawn and
pending-review content never reaches this module (the SQL filters it).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from marocassist.knowledge import fts, normalise
from marocassist.knowledge.fts import ChunkHit, SearchTimeout

MAX_RESULTS = 6
MAX_CHUNKS_PER_ITEM = 2
PARTIAL_MATCH_WEIGHT = 0.5
MAX_WEAK_RESULTS = 3

MatchStatus = Literal["direct", "no_direct_match", "out_of_scope"]

W_STATUS = {"published": 1.0, "expired": 0.5}
W_SOURCE = {1: 1.0, 2: 0.9, 3: 0.5}
FRESHNESS_FLOOR = 0.5
FRESHNESS_DECAY_DAYS = 180

__all__ = [
    "MatchStatus",
    "Result",
    "ScoredHit",
    "SearchTimeout",
    "about_query",
    "rerank",
    "search",
]


@dataclass(frozen=True)
class ScoredHit:
    hit: ChunkHit
    score: float
    partial: bool


@dataclass(frozen=True)
class Result:
    query: normalise.PreparedQuery
    hits: tuple[ScoredHit, ...]
    # KB-3: "direct" when at least one hit contains every content word;
    # otherwise "no_direct_match", with at most MAX_WEAK_RESULTS weak hits;
    # "out_of_scope" (KB-3.6), without hits, for a question about a Dutch
    # document or register.
    match: MatchStatus = "no_direct_match"
    # The consulate filter actually applied, and whether the query named it.
    consulate: str | None = None
    consulate_from_query: bool = False


def freshness(review_due_at: date, today: date) -> float:
    """1.0 until the review date, then a linear decay to FRESHNESS_FLOOR."""
    overdue = (today - review_due_at).days
    if overdue <= 0:
        return 1.0
    return max(FRESHNESS_FLOOR, 1.0 - overdue / FRESHNESS_DECAY_DAYS)


def score(hit: ChunkHit, today: date, *, partial: bool = False) -> float:
    value = (
        hit.rank
        * W_STATUS.get(hit.status, 0.0)
        * freshness(hit.review_due_at, today)
        * W_SOURCE.get(hit.source_rank, W_SOURCE[3])
    )
    return value * PARTIAL_MATCH_WEIGHT if partial else value


def rerank(
    strict: Sequence[ChunkHit],
    partial: Sequence[ChunkHit],
    *,
    today: date,
    limit: int = MAX_RESULTS,
) -> tuple[ScoredHit, ...]:
    """Merge both passes, then cap per item and in total. Every full match
    ranks before every partial one; a chunk found by both passes keeps its
    full-match entry. Within each group the order is by score. At most
    MAX_WEAK_RESULTS partial chunks are kept."""
    best: dict[tuple[str, str, int], ScoredHit] = {}
    for hits, is_partial in ((strict, False), (partial, True)):
        for hit in hits:
            key = (hit.item_id, hit.lang, hit.ordinal)
            if hit.status not in W_STATUS or key in best:
                continue
            best[key] = ScoredHit(hit, score(hit, today, partial=is_partial), is_partial)
    ordered = sorted(
        best.values(),
        key=lambda s: (s.partial, -s.score, s.hit.item_id, s.hit.lang, s.hit.ordinal),
    )
    per_item: dict[str, int] = {}
    kept: list[ScoredHit] = []
    weak = 0
    cap = max(1, min(limit, MAX_RESULTS))
    for scored in ordered:
        count = per_item.get(scored.hit.item_id, 0)
        if count >= MAX_CHUNKS_PER_ITEM or (scored.partial and weak >= MAX_WEAK_RESULTS):
            continue
        weak += scored.partial
        per_item[scored.hit.item_id] = count + 1
        kept.append(scored)
        if len(kept) == cap:
            break
    return tuple(kept)


def search(
    query: str,
    *,
    ui_lang: str,
    country: str = "NL",
    consulate: str | None = None,
    kinds: Sequence[str] | None = None,
    service: str | None = None,
    limit: int = MAX_RESULTS,
    today: date | None = None,
    session_factory: Any = None,
) -> Result:
    """Search published knowledge. Raises `SearchTimeout` when a statement
    exceeds the timeout."""
    prepared = normalise.prepare(query, ui_lang)
    named = prepared.consulate
    applied = named or consulate
    from_query = named is not None
    if prepared.scope == "foreign":
        return Result(
            prepared, (), match="out_of_scope", consulate=applied, consulate_from_query=from_query
        )
    if not prepared.words:
        return Result(prepared, (), consulate=applied, consulate_from_query=from_query)
    today = today or date.today()
    required = normalise.strict_words(prepared)
    with fts.search_session(session_factory=session_factory) as session:
        # Only the words that are searched need related terms; the SQL looks
        # up at most twelve words, so function words must not use them up.
        searched = list(dict.fromkeys(required + prepared.content + prepared.consulate_words))
        lookup = fts.expand_terms(session, normalise.lookup_words(searched), prepared.langs)
        expansions = normalise.with_variants(searched, lookup.expansions)
        options: dict[str, Any] = {
            "country": country,
            "consulate": applied,
            "kinds": kinds,
            "limit": MAX_RESULTS,
            "service": service,
        }
        # Whether a word is a domain term does not depend on the search
        # languages: the lookup returns the canonical keys of every seed
        # (migration 0004, M-K1).
        terms = normalise.domain_words(required, lookup.keys)
        topics = normalise.word_keys(terms, lookup.keys)
        allowed = direct_allowed(prepared, required, terms)
        first = fts.search_chunks(
            session, normalise.fitted_tsquery(required, expansions), prepared.langs, **options
        )
        # Without enough evidence for a direct answer, the hits of the strict
        # pass are kept as weak suggestions only.
        strict, weak = about_query(first, topics) if allowed else ([], list(first))
        if allowed and not strict and normalise.coordinated(prepared, terms):
            # "paspoort en identiteitskaart": two requests in one question;
            # an item about either one answers part of it.
            either = normalise.any_word_tsquery(terms, expansions)
            strict, mentions = about_query(
                fts.search_chunks(session, either, prepared.langs, **options), topics
            )
            weak += mentions
        elif allowed and not strict and terms and len(terms) < len(required):
            # No item has every content word: the domain terms of the query
            # (the words the term table knows: paspoort, geboorte, ...) decide
            # on their own; the other words ("kost", "eisen") are allowed to
            # be missing from a direct match.
            only_terms = normalise.fitted_tsquery(terms, expansions)
            strict, mentions = about_query(
                fts.search_chunks(session, only_terms, prepared.langs, **options), topics
            )
            weak += mentions
        if not strict:
            weak_query = normalise.build_weak_tsquery(
                prepared.content,
                expansions,
                any_of=normalise.domain_words(prepared.content, lookup.keys),
            )
            if weak_query:
                weak += fts.search_chunks(session, weak_query, prepared.langs, **options)
            if named and prepared.content:
                # The question names a consulate but asks something the
                # corpus has no direct answer to (its phone number, say):
                # the items about that consulate are the useful suggestion.
                names = normalise.fitted_tsquery(prepared.consulate_words, expansions)
                weak += fts.search_chunks(session, names, prepared.langs, **options)
        if not strict and not weak and prepared.content:
            # Full-text search found nothing at all: a typo in a title word
            # ("paspoortt", "apostile") still suggests the item (M-K4, P3-R7).
            weak = fts.search_fuzzy(session, prepared.content, prepared.langs, **options)
    hits = rerank(strict, weak, today=today, limit=limit)
    return Result(
        prepared,
        hits,
        match="direct" if any(not h.partial for h in hits) else "no_direct_match",
        consulate=applied,
        consulate_from_query=from_query,
    )


def about_query(
    hits: Sequence[ChunkHit], topics: frozenset[str]
) -> tuple[list[ChunkHit], list[ChunkHit]]:
    """Split strict hits into those about what the query asks and those that
    only mention it (M-K5, defect D6). An item whose topic keys name a
    service or document (`ChunkHit.topic_keys`, only keys the term table
    knows) is about the query when one of them agrees with a canonical key
    of a domain term of the query. An item without such topic keys, or a
    query without domain terms, cannot be checked and stays a direct match."""
    if not topics:
        return list(hits), []
    about: list[ChunkHit] = []
    mentions: list[ChunkHit] = []
    for hit in hits:
        if not hit.topic_keys or any(
            _related(topic, key) for topic in hit.topic_keys for key in topics
        ):
            about.append(hit)
        else:
            mentions.append(hit)
    return about, mentions


def _related(topic: str, key: str) -> bool:
    """Equal keys, or one is a dotted refinement of the other
    (`passport` and `passport.renewal`)."""
    return topic == key or topic.startswith(key + ".") or key.startswith(topic + ".")


def direct_allowed(
    prepared: normalise.PreparedQuery, required: Sequence[str], terms: Sequence[str]
) -> bool:
    """Whether the strict passes may produce a direct match (KB-3.6, KB-3.9):
    never when the jurisdiction is uncertain; otherwise when the required words are
    content words and there are at least two of them or one is a domain
    term, or when the query names a consulate. Generic words alone
    ("consulaat", "documenten") and one unknown word ("inschrijven") are not
    enough evidence for an answer."""
    if prepared.scope != "consular":
        return False
    if prepared.consulate_words:
        return True
    if not prepared.content:
        return False
    return len(required) >= 2 or bool(terms)
