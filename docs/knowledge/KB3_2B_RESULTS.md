# KB-3 step 2b: search migration 0004 (implementation record)

Status: implemented on the local branch `knowledge-audit`, 2026-12-10, after
owner approval of step 2b and of the migration number. Not pushed. No real
content was added: the one content change is to a synthetic test item.

Scope approved on 2026-12-10: proposals M-K1 (exact term seeds first), M-K2
(grouped query), M-K5 (topic agreement for direct matches) and the trigram
fallback (M-K4). M-K3 (Arabic proclitics on the document side) was not part
of the approval and was not done. Owner decisions recorded the same day:
K-D8 (weak suggestions stay for questions with uncertain jurisdiction, see
[OWNER_DECISIONS](OWNER_DECISIONS.md)) and the migration numbering below.

Read together with [KB3_SEARCH_QUALITY](KB3_SEARCH_QUALITY.md) (part 1),
[KB3_PART2_RESULTS](KB3_PART2_RESULTS.md) (part 2) and
[KB1B_EVALUATION_RESULTS](KB1B_EVALUATION_RESULTS.md).

## 1. Migration number

Migration `0004_marocassist_search` (file
`backend/src/marocassist/migrations/versions/0004_knowledge_search.py`),
revising `0003_marocassist_knowledge`. The Phase 4 plan reserved
`0004_assistant`; it becomes **`0005`**, and the Phase 4 documents on the
`phase-4` branch are updated when WP C starts (K-D6: migration numbers are
agreed between the two branches before either adds one).

The migration changes functions only: no table, column, index or table
grant. Downgrade restores the two 0003 functions from that revision's own
builders; the round trip 0004 -> 0003 -> 0004 was run on the local test
database.

## 2. What changed

| Id | Change | Where |
|---|---|---|
| M-K2 | `knowledge_search(p_terms text[], p_groups int[], p_clauses int[], p_langs, p_country, p_consulate, p_kinds, p_limit)` replaces the `websearch_to_tsquery(text)` version. The query is clauses of groups of alternatives; the tsquery is built in SQL with two new aggregates (`kn_tsq_any`, `kn_tsq_all` over `tsquery_or` / `tsquery_and`) from `phraseto_tsquery` of each term. | migration, `fts.search_chunks`, `normalise.TsQuery` |
| M-K2 | Python builds a `TsQuery` (clauses, groups, alternatives) instead of a DNF string. The 1024-character limit and its fitting are gone; the SQL limit is 256 terms, and more terms, or arrays of unequal length, match nothing instead of a shortened query. | `normalise` |
| M-K1 | `knowledge_expand_terms` returns `(word, canonical_key, exact, term)`: one row per seed with a NULL term, then the expansions in the query languages or Darija. A word with an exact seed gets no trigram seed. Whether a word is a domain term no longer depends on the search languages, so the second lookup over all languages is gone. | migration, `fts.expand_terms` (`TermLookup`), `retrieval` |
| M-K5 | `knowledge_search` returns `topic_keys`: the item's topic keys that are a canonical key of some term. A strict hit is a direct match only when one of those keys agrees with a canonical key of a domain term of the query (equal, or one a dotted refinement of the other). Otherwise the item only *mentions* what was asked and becomes a weak suggestion. Items without such topic keys, and queries without domain terms, are not checked. | migration, `retrieval.about_query` |
| M-K4 | `knowledge_search_fuzzy(words, langs, country, consulate, kinds, limit)`: `word_similarity` >= 0.6 of content words of five or more characters against item titles and keywords (`match_text`), first chunk per item, same filters as the full-text search. Used only when every other pass found nothing; its hits are weak suggestions. | migration, `fts.search_fuzzy`, `retrieval` |

Deviation from the proposal (M-K1): the proposal also raised the trigram
seed threshold from 0.4 to 0.5. Measured on the test database, 0.5 removes
true spelling variants and keeps the false join it was meant to stop:

| Pair | Similarity | Kind |
|---|---|---|
| `الباسبور` / `باسبور` (al-basbor) | 0.45 | true variant |
| `wakala` / `wkala` | 0.44 | true variant |
| `kefala` / `kafala` | 0.40 | true variant |
| `nationale` / `nationalite` | 0.57 | false join |

With 0.5 the extended evaluation lost five questions (ar-11, ary-16, ary-21,
ary-22, ary-37) and the held-out Darija set fell from 0.94 to 0.85 (Arabic
script 1.00 to 0.81). The threshold stays 0.4. A false join can still add a
key to the query; M-K5 limits the harm, because the item must be *about*
one of the query's keys.

Content change: the synthetic item `fixture.eval.death-repatriation` had
topic `death` only, so "rapatriement du corps au Maroc" (fr-27, domain term
`repatriation`) lost its direct match under M-K5. Its topics are now
`death, repatriation`. This was changed after seeing the result; it is the
kind of content rule M-K5 needs (section 5).

## 3. Results

Extended corpus, 150 questions (143 measurable), the same code before
(`63f8915`, migration 0003) and after (migration 0004), same database.

| Metric | Before | After |
|---|---|---|
| recall@6 | 0.958 | 0.958 |
| precision@6 | 0.787 | 0.792 |
| direct precision@6 | 0.651 | **0.762** |
| MRR | 0.930 | 0.944 |
| no result | 0.035 | 0.035 |
| out of scope: direct match | 0 of 7 | 0 of 7 |
| wrong consulate, withdrawn, missing sources | 0 | 0 |
| scope set: wrong direct answers | 0 | 0 |
| scope set: passed | 32 of 33 (c-04) | 32 of 33 (c-04) |
| Darija held-out: all / Arabic script | 0.94 / 1.00 | 0.94 / 1.00 |
| Darija, Arabic script, on the 150 | 0.88 | 0.88 |
| latency p50 / p95 / max (ms) | 49 / 98 / 187 | 36 / 52 / 109 |

- No question changed from found to not found or from direct to not
  direct. 38 questions have a shorter list of direct matches and none a
  longer one: the removed direct matches are items that only mention the
  document (nl-12 "bewijs van consulaire inschrijving" now has the
  consular-card item as its only direct match; the identity-card item is a
  suggestion).
- The trigram fallback changed nothing on this set: no question has a typo
  in a title word. It is covered by an integration test only.
- Latency: the grouped query is shorter than the DNF string it replaces.
  Measured on a developer machine; not a production figure.

Not met, unchanged by this step: Darija in Arabic script on the 150
questions (0.88, target 0.90); c-04 (an apostille on a Dutch birth
certificate is a suggestion, not a direct answer).

## 4. Tests

- Unit (`test_knowledge_search.py`): query structure and the
  `p_terms`/`p_groups`/`p_clauses` arrays; hostile expansions stay plain
  words; fitting within the term limit (with a lowered limit); topic
  agreement (`about_query`), including dotted keys and unchecked items;
  canonical keys through Arabic variants. `test_unit.py`: `fts` may also
  call `knowledge_search_fuzzy`.
- Integration (`test_knowledge_integration.py`): one clause of two groups
  is `(a | b) & c`; two clauses are an OR; a multi-word alternative is a
  phrase; unequal arrays, 257 terms and empty arrays match nothing, 256
  terms work; only term-known topic keys are returned; a word with an exact
  seed gets no trigram seed; the fuzzy function finds a typo in a title,
  respects status and language, ignores short words. Hostile raw text now
  reaches the SQL as phrase terms without Python cleaning.
- Evaluation (`test_knowledge_eval150_integration.py`): direct precision@6
  >= 0.75 and nl-12 has only the consular-card item as a direct match.
- All suites: 947 unit, 133 integration; ruff, mypy, import contracts
  green; the OpenAPI contract is unchanged.

## 5. Limits and follow-ups

- M-K5 depends on content: an item's topic keys must use the canonical keys
  of the term table, and must list every service the item is about. Two
  synthetic items use topic keys the term table does not know
  (`attestation`, `legalisation`), so they are never checked. Proposal for
  KB-2: a validation rule that every topic key of a published item is a
  canonical key of a term, and the reviewer checklist item "are the topic
  keys complete".
- The evaluation sets were written by the developer; the Darija questions
  and terms have not been reviewed by a native speaker
  ([DARIJA_NATIVE_REVIEW](DARIJA_NATIVE_REVIEW.md) is still open).
- M-K3 (proclitics on the document side) is still a proposal.
- The fuzzy threshold (0.6, five characters) is not measured on real typos.
