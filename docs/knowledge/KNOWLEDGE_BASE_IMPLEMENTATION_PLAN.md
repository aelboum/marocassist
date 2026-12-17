# Knowledge base implementation plan

Status: 2026-12-09, updated after the KB-1 baseline. No code is implemented yet. No work package may
start without explicit owner approval. All technical work uses fixtures;
real content waits for the publication gate (CONTENT_GOVERNANCE section 1).

## 1. Existing and missing parts (summary)

| Part | State | Plan |
|---|---|---|
| Schema, loader, FTS, catalogue API, source cards, review report job | Built and tested (Phase 3) | Keep |
| Evidence pack and output checks | Built, used by Phase 4 later | Keep |
| Real content | None | Owner and editor track (section 3) |
| Service taxonomy, requirements and steps | Missing | KB-2 |
| Services per consulate; three consulates without fixtures | Missing | KB-4 |
| Search quality (Darija terms, typos on text, consulate hint) | Partial | KB-3 |
| Metrics precision@6, no-result, wrong consulate, source cards; 150 questions | Missing | KB-1 |
| Translation governance | Partial | KB-5 |
| Web UI for browsing services, facts, steps, filters | Partial | KB-6 |
| Editor view of the review report | Missing | KB-7 |
| Editorial tenant, second reviewer, CODEOWNERS, legal answers | Open owner actions | Section 3 |

Full detail: [KNOWLEDGE_BASE_AUDIT](KNOWLEDGE_BASE_AUDIT.md).

## 2. Work packages (development)

Estimates are developer days for one developer familiar with the codebase,
including tests and documentation.

### KB-1 Evaluation harness and question set (3-4 days) - COMPLETE (KB-1b done, uncommitted)

Status 2026-12-09: **baseline measured**, see
[KB1_BASELINE_RESULTS](KB1_BASELINE_RESULTS.md). All 150 questions were run
against the existing 9-item fixture corpus without code changes: recall@6
0.94 overall (nl 1.00, fr 1.00, ar 0.94, Darija 0.83, Darija in Arabic
script 0.70), precision@6 0.30, no-result rate 0.04 (Darija 0.13),
wrong-consulate 9 of 10 without filter and 0 with filter. 60 questions are
not measurable because five services and three consulates have no test
item.

Update 2026-12-09, KB-1b done on the local branch (uncommitted), see
[KB1B_EVALUATION_RESULTS](KB1B_EVALUATION_RESULTS.md): golden file with the
150 questions verbatim, synthetic overlay fixtures for the five services and
three consulates (with an expired and a withdrawn item), runner and metrics
in `tests/knowledge_eval_150.py`, integration test with regression floors.
The metrics live in the test runner, not in `evaluation.py`, so the
Phase 3 gate and its module stay unchanged. Still open: native review of
the Arabic and Darija questions (P2-F5).

Original KB-1b list (for reference):
- the new metrics in `evaluation.py` (precision@6, strict precision,
  no-result, correct no-answer, wrong consulate, source-card correctness);
- fixture items for the five uncovered services and three consulates, with
  competing current, expired and withdrawn items;
- the 150 questions as a golden file in the repository format;
- native review of the Arabic and Darija questions (P2-F5).

Original scope:

- Tasks: add precision@6, no-result rate, correct no-answer rate,
  wrong-consulate rate and source-card correctness to `evaluation.py`;
  extend the fixture corpus (11 services, 4 consulates, stale cases, Darija
  terms); add the 150 fictional questions of SEARCH_EVALUATION_PLAN
  section 5 in the existing golden format; record a baseline report.
- Depends on: nothing. Precision@6 by service key becomes gated after KB-2.
- Risks: Arabic and Darija questions need native review (P2-F5) before they
  gate a release; until then they are reported only.
- Acceptance: all metrics reported per language; existing gates still pass;
  baseline stored in the docs.
- Tests: unit tests for each metric on hand-made result lists; the
  integration evaluation run.

### KB-2 Service model: service key, requirements, steps (5-7 days) - DONE 2026-12-16

Implemented on branch `kb-2` with migration `0005_knowledge_services`; see
[KB2_SERVICE_MODEL](KB2_SERVICE_MODEL.md). The Phase 4 assistant migration
becomes `0006`.


- Tasks: closed list of service keys; `service_key` on items; structured
  `requirements` (document list with conditions) and `steps` (ordered list)
  in item texts, validated per language to have the same structure as the
  source text; catalogue API `GET /services` and `GET /services/{key}`;
  search filter by service.
- Depends on: K-D2 (accepted); migration number coordinated with the
  Phase 4 branch, which plans `0004_assistant` (K-D6); KB-1b fixtures help
  but are not required.
- Risks: schema change on the global knowledge tables; must stay additive
  so the loader keeps replacing content in one transaction.
- Acceptance: loader dry run rejects an item without a valid service key or
  with mismatching step counts between languages; API returns services with
  their items; import-linter contracts unchanged.
- Tests: validation unit tests, loader integration tests, API tests.

### KB-3 Search quality within ADR-0007 (4-6 days) - PART 1 DONE (uncommitted)

Update 2026-12-09, see [KB3_SEARCH_QUALITY](KB3_SEARCH_QUALITY.md): word
classes (function, generic, consulate name, content), direct passes on all
content words and then on domain terms, weak pass of at least two content
words capped at three results, `match = direct | no_direct_match`, Arabic
and Darija proclitics, Darija function words, consulate detection, evidence
from direct hits only, web notice. Found and fixed: the Phase 3 "all words"
tsquery was not strict (operator precedence). Results on the extended
corpus: recall@6 0.94, precision@6 0.77, MRR 0.90, wrong consulate 0,
withdrawn 0; **not met**: out-of-scope 6 of 7 (nl-39), Darija no-result
0.14; regressions against the old code on the same corpus: recall 0.97 to
0.94, Darija recall 0.97 to 0.86. Open: migrations M-K1 to M-K4 (proposed,
not written), ~150 reviewed Darija terms (needs a native reviewer), trigram
fallback on `match_text`.


- Tasks: about 150 reviewed Darija terms (Arabic and Latin script) and
  synonyms per service; trigram fallback on `match_text` when full-text
  search returns nothing (index already exists, P3-R7); consulate-name hint
  from the query; keep the 200 ms timeout.
- Added after the KB-1 baseline (priority order): limit the any-word
  fallback (common domain words, cap partial results, "no direct match"
  label); split Arabic and Darija proclitics (فـ, و, بـ, لـ) on unmatched
  query words; French loanwords in Darija (لاكارط, la carte); official-term
  synonyms (célibat, adoul, exequatur, immatriculation, apostille).
- Depends on: KB-1 baseline (done); KB-1b for measuring the uncovered
  services.
- Risks: trigram fallback can lower precision; it only runs on empty
  results and is marked as a partial match. Production `pg_trgm` support
  must be confirmed (D-10).
- Acceptance: every metric equal or better than the KB-1 baseline; `ary`
  recall@6 >= 0.75 in both scripts (baseline Arabic script 0.70) and other
  languages >= 0.85 on the fixture set; Darija no-result rate <= 0.05
  (baseline 0.13); no full match for out-of-scope questions; wrong-consulate
  rate without filter 0 (baseline 9 of 10); p95 latency within the existing
  budget.
- Tests: SQL function tests, search integration tests, evaluation run.

### KB-4 Consulate completeness (2-3 days) - DONE 2026-12-17

Implemented on branch `kb-4` with migration `0006_consulate_completeness`;
see [KB4_CONSULATE_COMPLETENESS](KB4_CONSULATE_COMPLETENESS.md). The Phase 4
assistant migration becomes `0007`.


- Tasks: attribute kind `services` (list of service keys offered, with
  source and status); fixtures for all four consulates; UI and API label
  for conflicting or single-source attributes; keep jurisdictions empty
  until an official source exists.
- Depends on: KB-2 service keys (can start in parallel with a provisional
  list).
- Risks: none beyond KB-2.
- Acceptance: loader refuses unverified hours and jurisdictions (existing)
  and services without a source; consulate page shows per-attribute status.
- Tests: validation and API tests.

### KB-5 Translation governance (3-4 days)

- Tasks: `source_lang` and source-text hash on translated texts; separate
  translation approver who differs from the translator; automatic checks
  (numbers equal facts, glossary terms, step and document counts); stale
  translation goes back to `pending_review` when the source changes.
- Depends on: owner decision K-D5; KB-2 for step counts.
- Acceptance: loader rejects a translation with a changed amount, a missing
  glossary term or a different number of steps; rejects translator =
  approver.
- Tests: validation unit tests with fixture pairs.

### KB-6 Web: knowledge without AI (7-9 days)

- Tasks: see section 5. Services overview, service page (requirements
  checklist, steps, fees from facts, consulate notes, source cards, last
  verified date), consulate pages, search with filters for service,
  consulate and content type, language switch with fallback notice, report
  form on every page, RTL layout for Arabic.
- Depends on: KB-2, KB-4.
- Risks: accessibility and RTL; strings in four languages need review.
- Acceptance: every user task in section 5 works with fixtures; WCAG 2.2 AA
  checks pass; no external requests from the browser except to official
  source links opened by the user.
- Tests: component tests, i18n key completeness test, build.

### KB-7 Editor view of the review report (2-3 days)

- Tasks: read-only page or CLI for editors in the editorial tenant listing
  items due, expired, reported and conflicting, with counts only from the
  aggregate table.
- Depends on: editorial tenant (G2) for real use; fixture-testable now.
- Acceptance: only users of the editorial tenant with an editor permission
  can see it; no user identities are shown.
- Tests: permission tests, RLS tests.

### KB-8 Documentation and security follow-up (2 days)

- Tasks: update the editor runbook, the Phase 3 docs references, the threat
  model (see [KNOWLEDGE_BASE_SECURITY_REVIEW](KNOWLEDGE_BASE_SECURITY_REVIEW.md)),
  and the owner-actions list.

**Total development: 28 to 38 developer days** (about 6 to 8 weeks for one
developer), not counting the editorial work in section 3.

## 3. Owner and editorial track (parallel, not development)

| Step | Who | Blocks |
|---|---|---|
| Appoint the second independent reviewer (P3-D3) | Owner | Any approval of real content |
| Create the editorial tenant and set `MAROCASSIST_EDITORIAL_TENANT_ID` (P3-D10) | Owner / operator | Loader publish, review report |
| Branch protection and CODEOWNERS for `knowledge/` (P2-F7) | Owner | Any real content PR |
| Legal answers Q-K1, Q-K2, Q-K5, Q-K6 | Owner with counsel | Publication |
| Private drafting workspace (K-D1) | Owner | Writing real drafts |
| Read Moroccan sources from a residential network (O-1); ask consulates (O-2); request permission (O-3); record Dutch reuse terms (O-4) | Owner / editor | Verified Moroccan facts |
| Draft services 1-4 of the catalogue in Dutch, review, then French and Arabic | Editors | First content release |

Editorial estimate (indicative): 1 to 2 days per service in Dutch including
source work, half a day of review, 1 day per translation and half a day of
translation review. The first release (4 services, nl/fr/ar) is therefore
roughly 15 to 25 person-days of editorial work.

## 4. Order and parallel work

```
Owner track:  G1 reviewer | G2 tenant | G4 CODEOWNERS | G3 legal | O-1..O-4 | drafts (private)
                                                                                     |
Dev:  KB-1 ──> KB-3 ───────────────┐                                                 |
      KB-2 (after K-D2) ──> KB-4 ──┼──> KB-6 ──> KB-8                                |
                     └──> KB-5 ────┘                                                 v
      KB-7 (any time)                                              first content release
```

- KB-1 baseline is done (2026-12-09). Next, each only with explicit owner
  approval: KB-1b and KB-2 can run in parallel; KB-3 can start with the
  fallback limit, proclitic splitting and terms (no dependency on KB-2);
  KB-7 and the owner track can run at any time.
- KB-4 and KB-5 follow KB-2; KB-6 follows KB-2 and KB-4.
- Relation to Phase 4 (paused after WP B on the local `phase-4` branch),
  decided in K-D6: KB-1 to KB-4 are completed before Phase 4 WP E (answer
  pipeline); Phase 4 WP C and D may continue in parallel. Migration numbers
  are agreed between the two branches before either adds a migration.

Recommended priority after the baseline:

1. KB-3 part 1: limit the any-word fallback, Darija terms and proclitics,
   official-term synonyms, consulate hint. Largest measured gaps. **Done
   2026-12-09 (uncommitted).**
2. KB-1b: fixtures for the uncovered services and consulates, metrics in
   code, golden file. Needed to measure KB-3 properly. **Done 2026-12-09
   (uncommitted).**
2a. KB-3 part 2 (jurisdiction, evidence threshold, Darija, out of scope,
   regression analysis): **done 2026-12-09 (uncommitted)**, see
   [KB3_PART2_RESULTS](KB3_PART2_RESULTS.md). Not met: Darija in Arabic
   script on the 150 questions (0.88; 1.00 on the held-out set); the
   base-corpus regression is explained, not closed.
2b. Migration 0004 with M-K1 (exact term seeds first), M-K2 (grouped
   query), M-K5 (topic agreement for direct matches) and the trigram
   fallback: **done 2026-12-10**, see [KB3_2B_RESULTS](KB3_2B_RESULTS.md).
   Direct precision@6 0.65 to 0.76, recall unchanged. Still open: native
   review of [DARIJA_NATIVE_REVIEW](DARIJA_NATIVE_REVIEW.md); M-K3.
3. KB-2: service key, requirements and steps (migration 0005). **Done
   2026-12-16**, see [KB2_SERVICE_MODEL](KB2_SERVICE_MODEL.md).
4. KB-4: consulate services attribute and the K-D7 display rule.

## 5. Product experience without AI (proposal for KB-6)

Pages, all behind sign-in as today (P3-D8):

1. **Knowledge home**: search box; tiles for the 11 services; "your
   consulate" card from the profile; language switch.
2. **Search results**: filters for service, consulate and content type;
   each result shows title, short explanation, consulate scope, status
   badge (current, under review, expired) and "last checked on" date;
   partial matches are labelled; no-result page links to the services
   overview and the official sources.
3. **Service page**: who it is for; requirements checklist (printable);
   numbered steps; appointment and online-start notes; fees rendered from
   facts with validity dates; "differs per consulate" box; source cards
   with "open official page"; last checked and next check date; report
   button.
4. **Consulate page**: display name, physical location (Schiedam for
   Rotterdam), address, contact with status label, "opening hours not
   available, check the official source", services offered with source.
5. **Language**: content in nl, fr, ar (RTL); missing translation falls
   back to Dutch with a notice; Darija questions are understood by search.

Wording rule on every page: MarocAssist is not an official source; the
official page decides (disclaimer text pending Q-K3).

## 6. Owner decisions

K-D1 to K-D7 were **accepted on 2026-12-09**; text, reasons, consequences
and dependencies are in [OWNER_DECISIONS](OWNER_DECISIONS.md).

| ID | Decision (accepted) |
|---|---|
| K-D1 | Editorial content is developed in a private environment outside the public repository |
| K-D2 | Service codes, document lists and step-by-step procedures; separate migration later |
| K-D3 | Darija first as a search language, not as a published answer language |
| K-D4 | Dutch is the primary language for own explanations; official sources lead for official facts |
| K-D5 | Translations need a separate review by a second reviewer |
| K-D6 | KB-1 to KB-4 before Phase 4 WP E |
| K-D7 | Consulate e-mail addresses not shown until verified by a Moroccan official source |

Still open and still blocking publication: P3-D3, P3-D10, P2-F7, Q-K1,
Q-K2, Q-K5, Q-K6. Each next work package (KB-1b, KB-2, KB-3, ...) starts
only with explicit owner approval.
