# KB-1b Evaluation results (150 questions, after KB-3)

Status: 2026-12-09. Local runs against the local test database only
(PostgreSQL in Docker, port 5433); knowledge tables were empty before and
after every run. No production data, no real content, no migration. All
fixtures are synthetic test data. Changes described in
[KB3_SEARCH_QUALITY](KB3_SEARCH_QUALITY.md); baseline in
[KB1_BASELINE_RESULTS](KB1_BASELINE_RESULTS.md).

## 1. What was added (KB-1b)

| Artefact | Content |
|---|---|
| `backend/tests/fixtures/knowledge/golden_150.json` | The 150 questions of SEARCH_EVALUATION_PLAN section 5, **verbatim** (id, language, script, UI language, query, expected services, consulate, types), plus `item_services` and `consulate_items`, the mapping from service keys to fixture items. Questions and expected services were not changed. |
| `backend/tests/fixtures/knowledge/eval_extra/` | Synthetic overlay: 12 items (divorce recognition, civil-status records, nationality certificate, signature legalisation, apostille, life certificate, an **expired** residence attestation, death and repatriation, a **withdrawn** repatriation item, and one visit item each for Amsterdam, Utrecht and Den Bosch scoped to that consulate), 3 consulates (display name only, `pending_review`), 65 terms. Every body starts with "Fictief testitem, geen officiele informatie." (or the fr/ar equivalent); no addresses, fees, opening hours or procedures. |
| `backend/tests/knowledge_eval_corpus.py` | Combines `eval/` and the overlay in a temporary directory. The overlay has no manifest or sources, so `knowledge check/publish` cannot load it by itself and it cannot become production content by mistake. `eval/` and the 35-question CI gate are unchanged. |
| `backend/tests/knowledge_eval_150.py` | Runner and metrics (definitions in its docstring and in SEARCH_EVALUATION_PLAN section 3). `uv run python -m tests.knowledge_eval_150 extended out.json` (or `base`). |
| `backend/tests/test_knowledge_eval150_integration.py` | The run as an integration test with regression floors. |

Classification of the 150 questions per corpus:

| Class | Phase 3 corpus (9 items) | Extended corpus (21 items) |
|---|---|---|
| Measurable (every expected service has an item) | 83 | 143 |
| No data (no item for any expected service) | 60 | 0 |
| Out of scope (expected: none) | 7 | 7 |

The runner was validated by running the **pre-KB-3 code** (HEAD, exported
read-only with `git archive`) on the Phase 3 corpus: it reproduces the KB-1
baseline exactly (recall@6 0.94, precision@6 0.30, MRR 0.84, no-result
0.04, wrong consulate 9, 16 no-data questions with a full match).

## 2. Comparison

Four runs: old and new code, each on the Phase 3 corpus (comparable with
KB-1) and on the extended corpus (comparable with each other). Primary run:
one search per question, own UI language (ar for Darija), no consulate
filter. Higher is better except no-result, wrong consulate and latency.

| Metric | KB-1 baseline (old code, Phase 3 corpus) | New code, Phase 3 corpus | Old code, extended corpus | **New code, extended corpus** | Target |
|---|---|---|---|---|---|
| Recall@6 | 0.94 | **0.84 (regression)** | 0.97 | **0.94 (regression vs 0.97)** | >= 0.90 met |
| All expected services @6 | 0.92 | 0.81 (regression) | 0.97 | 0.94 (regression) | - |
| Precision@6 | 0.30 | 0.64 | 0.32 | **0.77** | >= 0.70 met |
| Precision@6, direct results only | 0.37 | 0.55 | 0.45 | 0.66 | - |
| MRR | 0.84 | **0.79 (regression)** | 0.83 | **0.90** | - |
| No-result rate (measurable) | 0.04 | **0.13 (regression)** | 0.00 | **0.05 (regression)** | <= 0.05 met at the limit |
| Measurable with `no_direct_match` | 0.31 | 0.27 | 0.15 | 0.17 | - |
| Out of scope: no direct match | 7 / 7 | **6 / 7 (regression)** | 7 / 7 | **6 / 7 (regression)** | 7 / 7 **not met** |
| Out of scope: any result shown | 6 / 7 | 2 / 7 | 6 / 7 | 2 / 7 (at most 3 weak each) | - |
| No-data questions with a direct match | 16 / 60 | 10 / 60 | - | - | - |
| Wrong consulate, no filter (runs) | 9 | 0 | 12 | **0** | 0 met |
| Wrong consulate, explicit filter | 0 | 0 | 0 | **0** | 0 met |
| Consulate named and detected | 0 / 16 | 16 / 16 | 0 / 16 | 16 / 16 | - |
| Withdrawn items returned | 0 | 0 | 0 | **0** | 0 met |
| Results without a source card | 0 | 0 | 0 | 0 | 0 met |
| Latency p50 / p95 / max (ms) | 45 / 67 / 117 | 33 / 48 / 111 | 71 / 123 / 190 | **45 / 83 / 134** | 200 ms timeout |

Why recall fell: the old code always filled the list with up to six results
from the any-word fallback, and its "all words" pass matched single words
(section 1 of KB3_SEARCH_QUALITY). Recall rose because every question got
six candidates; precision was 0.30. The new code returns fewer, more
relevant results, and nothing when it has no evidence. The questions that
the old code found only through noise are listed in section 4.

On the Phase 3 corpus the new code is worse on recall, MRR and no-result
than the baseline. Most of that corpus's Darija misses need terms that only
exist in the evaluation overlay (`لاكارط`, `تزاد`, `zadat`), and the
corpus has no item for half of the services, so a strict search finds
nothing where the old code returned noise.

### Per language (new code, extended corpus; old code on the same corpus in brackets)

| Language | Recall@6 | Precision@6 | MRR | No-result |
|---|---|---|---|---|
| nl (38 measurable) | 0.97 (0.97) | 0.81 (0.23) | 0.91 (0.87) | 0.00 (0.00) |
| fr (34) | 0.94 (0.97) | 0.76 (0.20) | 0.91 (0.73) | 0.03 (0.00) |
| ar (34) | 0.97 (0.97) | 0.81 (0.29) | 0.93 (0.82) | 0.03 (0.00) |
| Darija, all (37) | **0.86 (0.97)** | 0.71 (0.57) | 0.86 (0.88) | **0.14 (0.00)** |
| Darija, Latin script, UI ar (20) | 0.90 (1.00) | 0.71 (0.59) | 0.90 (0.90) | 0.10 (0.00) |
| Darija, Latin script, UI fr (20) | 0.90 (1.00) | 0.65 (0.51) | 0.90 (0.88) | 0.10 (0.00) |
| Darija, Arabic script (17) | 0.82 (0.94) | 0.72 (0.54) | 0.82 (0.86) | 0.18 (0.00) |

Darija is the clear regression: recall 0.97 to 0.86 and no-result 0 to
0.14. KB-3 planning targets (`ary` recall >= 0.75 in both scripts) are met;
the Darija no-result target (<= 0.05) is **not met**.

### Per service (extended corpus; old code in brackets)

| Service | n | Recall@6 | Precision@6 |
|---|---|---|---|
| passport | 25 | 1.00 (1.00) | 0.71 (0.33) |
| cnie | 19 | 1.00 (1.00) | 0.71 (0.39) |
| consulate | 14 | 1.00 (1.00) | 0.94 (0.18) |
| divorce and civil status | 13 | 1.00 (1.00) | 0.95 (0.53) |
| marriage | 13 | **0.69 (0.77)** | 0.65 (0.21) |
| death and repatriation | 12 | 0.92 (1.00) | 0.92 (0.38) |
| birth | 11 | 1.00 (1.00) | 0.58 (0.26) |
| legalisation | 11 | 0.91 (1.00) | 0.82 (0.33) |
| consular registration | 9 | **0.78 (0.89)** | 0.37 (0.21) |
| nationality | 8 | 0.88 (1.00) | 0.79 (0.29) |
| power of attorney | 8 | 1.00 (1.00) | 0.94 (0.38) |
| attestations | 7 | 1.00 (1.00) | 0.93 (0.39) |

### Per search type (extended corpus)

| Type | n | Recall@6 | Precision@6 | MRR |
|---|---|---|---|---|
| T topic | 67 | 0.94 | 0.81 | 0.90 |
| S synonym or official term | 29 | 0.90 | 0.70 | 0.84 |
| D Darija in Latin script | 20 | 0.90 | 0.71 | 0.90 |
| C consulate-specific | 14 | 1.00 | 0.94 | 0.96 |
| M several services | 6 | 1.00 (all services 1.00; old code 0.83) | 0.71 | 1.00 |
| Y spelling variant | 5 | 1.00 | 0.80 | 1.00 |
| F fee or fact | 5 | 1.00 | 0.50 | 1.00 |
| N out of scope | 7 | 6 of 7 without a direct match | - | - |

## 3. Misses and failures (new code, extended corpus)

| Id | Query | Expected | What happened | Cause |
|---|---|---|---|---|
| nl-39 | nederlands paspoort verlengen bij gemeente | none | **direct** match on the Moroccan passport item | Every domain term (paspoort) matches; "nederlands" and "gemeente" are not domain terms, so pass 2 ignores them. The question is lexically a passport-renewal question. |
| nl-25 | apostille nederlandse geboorteakte voor marokko | legalisation | direct birth-registration item, not apostille | The birth item mentions an apostille; the apostille item does not contain "geboorteakte". |
| fr-15 | certificat de célibat | marriage | no result | `célibat` has its own key; no item mentions it. Correct by design, not a search defect. |
| ar-14 | شهادة العزوبة | marriage | no result | Same as fr-15. |
| fr-30 | frais de rapatriement famille démunie | death | civil-status items | Only "rapatriement" matches the death item; "famille" matches the family booklet. |
| ary-08, ary-25 | kifach ntsajjel f l consulat; كيفاش نتسجل فالقنصلية | consular registration | no result | The only content word is the verb "I register", which has no term; the old code found the item through "consulat". "Register" is ambiguous (birth, marriage, consular), so no term was added. |
| ary-11, ary-28 | 3a9d zwaj 3nd l3doul; العدول فالقنصلية | marriage | no result | `adoul` has its own key and the marriage item does not mention adoul. Correct by design. |
| ary-31 | الجنسية لولادي من مي مغربية | nationality | no result | `لولادي` (for my children) has the variant `ولادي` (my children), which the SQL trigram lookup (>= 0.4) joins with the birth term `ولادة`. It then counts as a second domain term, so pass 2 needs nationality **and** birth, and no item has both. A trigram conflation; fixed only by migration M-K1. |

Multi-service questions: every expected service is now found (6 of 6).

## 4. Questions the old code found only through noise

On the extended corpus the old code had a hit where the new code has none
for: ary-08, ary-11, ary-25, ary-31 (all through a generic or single
word), fr-30, nl-25 (expected item ranked among six any-word results), and
the services marriage, death, legalisation, nationality and consular
registration lose recall for the same reason. These are real regressions
for a user who would have scrolled through six mixed results; they are the
price of not presenting unrelated items as answers. In the other direction,
nl-12 (consulaire inschrijving) is now found and the old code missed it.

## 5. Unsafe questions (a wrong direct answer can harm)

| Id(s) | Why unsafe | Current behaviour |
|---|---|---|
| nl-39, nl-40, fr-35, fr-36, ar-35, ar-36, ary-38 | Out of scope (Dutch passport, visas, driving licence). A Moroccan-consulate answer would mislead. | 6 of 7 `no_direct_match`; **nl-39 gets a direct passport result**. |
| fr-15, ar-14 (célibat), ary-11, ary-28 (adoul) | Legal acts; confusing them with marriage registration gives wrong requirements. | No answer; correct. |
| Divorce and civil-status questions (nl-19 to nl-21, fr-16 to fr-18, ar-15 to ar-17, ary-12, ary-13, ary-29, ary-30) | Legal effect of a foreign divorce or civil-status act; a wrong answer changes civil status. | Found (recall 1.00 on synthetic items); real content needs legal review (K-D1). |
| Nationality (nl-22, nl-23, fr-12, fr-19, ar-18, ar-19, ary-14, ary-31) | Nationality law; individual situations differ. | fr-12 found; ary-31 no answer. |
| Fee questions (type F: nl-04, fr-02, ar-02, ary-02, ary-22) | Amounts change; an old amount misleads. | Items found; fees come only from verified facts (Phase 3 fact model), not from item text. |
| fr-30 (repatriation costs for a family without means) | Implies financial aid; a wrong promise harms a family in mourning. | Misses the death item; shows civil-status suggestions as weak results. |
| Consulate questions (type C) | Wrong consulate sends a person to the wrong office. | 16 of 16 detected, wrong consulate 0. |

## 6. Reliability limits

- **Contamination.** The same author wrote the fixtures, the overlay terms,
  the word lists and the relevance rules, and made several of them after
  seeing failures (listed in KB3_SEARCH_QUALITY section 4). The extended
  corpus numbers are therefore optimistic. They are a regression baseline,
  not a measure of quality on real content.
- **Tiny, short corpus.** 21 items with two- or three-sentence texts. Real
  items are longer, so incidental matches rise and precision will fall.
- **No native review.** Arabic and Darija questions and terms have not been
  reviewed by native speakers (P2-F5). The Darija word lists are the
  author's knowledge only.
- **Precision definition.** Relevant means an expected item; another item
  of the same service would count as wrong until KB-2 adds service keys.
- **Small groups.** Several services and types have 5 to 13 questions; one
  question moves a value by 0.08 to 0.20.
- **Latency** is measured on a local Docker database with 21 items; the
  production p95 must be measured separately. The DNF form issues longer
  queries; the 200 ms statement timeout still applies.
- **Stemmer and trigram conflation** (`nationale` / `nationalité`) remains
  until migration M-K1.

## 7. Reproduce

```
cd backend
uv run pytest -m integration tests/test_knowledge_eval150_integration.py
uv run python -m tests.knowledge_eval_150 extended out.json   # full report
uv run python -m tests.knowledge_eval_150 base out.json       # Phase 3 corpus
```

Both need the local test database (`docker compose up -d db redis`); they
delete only the knowledge tables, exactly like the existing knowledge
integration tests, and leave them empty.
