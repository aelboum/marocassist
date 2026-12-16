# KB-1 baseline: search quality with the 150 test questions

Status: measured on 2026-12-09. No application code, schema, migration or
repository file other than documentation was changed. The question set is
[SEARCH_EVALUATION_PLAN](SEARCH_EVALUATION_PLAN.md) section 5 (150
fictional questions). The decisions referred to are in
[OWNER_DECISIONS](OWNER_DECISIONS.md).

**Read this first.** The corpus searched is the existing fixture corpus of
9 test items. Five of the eleven services in the question set have no test
item at all, and only one of the four consulates has one. The numbers below
are real measurements of the current code on that corpus; they are **not**
a prediction of search quality on real content. Section 5 lists what this
baseline cannot show.

## 1. Method

### 1.1 Setup

| Item | Value |
|---|---|
| Code | `main` at `41ea169` (branch `knowledge-audit`, documentation changes only) |
| Search path | `marocassist.knowledge.catalogue.search`, the function the API uses, under the application role; same path as `tests/test_knowledge_eval_integration.py` |
| Database | Local Docker PostgreSQL used by the integration tests (`127.0.0.1:5433`), migrated with the existing migrations |
| Corpus | `backend/tests/fixtures/knowledge/eval/` published with the existing loader: 9 items (8 published, 1 withdrawn), texts in nl/fr/ar/en, 39 terms, 1 consulate (`nl-rotterdam`) |
| Evaluation date | 2026-11-21 (the fixed `today` of `golden.json`, so review dates behave as in CI) |
| Runner | A temporary script outside the repository (not committed). The knowledge tables held 0 items before the run, 9 during it and 0 after it. Like the integration tests, the run created one test user and personal workspace in the local test database. |
| External calls | None. No web search, no AI provider, no real personal data. |

### 1.2 Mapping questions to test items

The questions name service keys; the corpus has one item per topic. Mapping
used:

| Service key | Test item | Note |
|---|---|---|
| passport | `fixture.eval.passport-renewal` | |
| cnie | `fixture.eval.national-id-card` | |
| consular_registration | `fixture.eval.consular-card` | Closest item; the card is proof of registration |
| birth | `fixture.eval.birth-registration` | |
| marriage | `fixture.eval.marriage-registration` | |
| power_of_attorney | `fixture.eval.power-of-attorney` | |
| consulate (Rotterdam only) | `fixture.eval.consulate-visit` | Scoped to `nl-rotterdam` |
| divorce_civil_status, nationality, legalisation, attestations, death_repatriation | none | **No test item** |
| consulate (Amsterdam, Utrecht, 's-Hertogenbosch) | none | **No test item** |
| none (out of scope) | none | Expected: no answer |

Each question falls in one class:

| Class | Count | Meaning |
|---|---|---|
| Answerable | 83 | At least one expected test item exists (5 multi-service questions have one expected service without an item) |
| No test item | 60 | The expected service or consulate has no item: recall cannot be measured, but returned results show noise |
| Out of scope | 7 | Nothing should be found |

### 1.3 Runs

- **Primary run**: every question once, no consulate filter, interface
  language equal to the question language; Darija questions with interface
  language Arabic.
- **Consulate-filter run**: the 14 consulate questions again with the
  consulate filter set (as when the user's profile consulate is used).
- **Darija Latin script with French interface**: the 20 Latin-script Darija
  questions again with interface language French.

### 1.4 Metrics

| Metric | Definition used here |
|---|---|
| Recall@6 | Share of answerable questions with at least one expected item in the top 6 |
| All-expected@6 | Share of answerable questions with every expected item in the top 6 (matters for multi-service questions) |
| Precision@6 | Expected items in the results / number of results (at most 6), averaged over answerable questions; a question with no results counts as 0 |
| Strict precision@6 | Same, counting only full matches and leaving out results marked `partial` by the any-word fallback; averaged over questions that have full matches |
| MRR | Mean reciprocal rank of the first expected item |
| No-result rate | Share of answerable questions with zero results |
| Wrong-consulate rate | Questions naming one consulate that return an item scoped to another |
| Withdrawn leak | Withdrawn items returned at any rank |
| Latency | Wall-clock time of `catalogue.search` on a developer laptop |

## 2. Results

### 2.1 Overall and per language (primary run)

| Group | Questions | Answerable | Recall@6 | All-expected@6 | Precision@6 | Strict precision@6 | MRR | No-result rate |
|---|---|---|---|---|---|---|---|---|
| All | 150 | 83 | **0.94** | 0.92 | **0.30** | 0.52 | 0.84 | **0.04** |
| Dutch (nl) | 40 | 23 | 1.00 | 0.96 | 0.26 | 0.63 | 0.94 | 0.00 |
| French (fr) | 36 | 19 | 1.00 | 1.00 | 0.23 | 0.55 | 0.86 | 0.00 |
| Arabic (ar) | 36 | 18 | 0.94 | 0.94 | 0.27 | 0.47 | 0.78 | 0.00 |
| Darija (ary), all | 38 | 23 | **0.83** | 0.78 | 0.41 | 0.43 | 0.78 | **0.13** |
| Darija, Latin script | 20 | 13 | 0.92 | 0.92 | 0.38 | - | 0.88 | 0.08 |
| Darija, Arabic script | 18 | 10 | **0.70** | 0.60 | 0.45 | - | 0.65 | **0.20** |

Against the gates proposed in the evaluation plan: recall@6 passes for nl,
fr and ar (>= 0.85) and for Darija overall (>= 0.75) but **not** for Darija
in Arabic script (0.70); precision@6 **fails** everywhere (target 0.60);
the no-result rate passes overall (<= 0.05) but **fails** for Darija.

Darija in Latin script with a French interface gave nearly the same result
(recall@6 0.92, precision@6 0.36, MRR 0.85, no-result 0.08).

### 2.2 Per service (primary run, answerable questions only)

| Service | Questions | Answerable | Recall@6 | Precision@6 | MRR | No-result |
|---|---|---|---|---|---|---|
| passport | 25 | 25 | 1.00 | 0.35 | 0.97 | 0.00 |
| cnie | 19 | 19 | 0.89 | 0.30 | 0.86 | 0.11 |
| consular_registration | 9 | 9 | 1.00 | 0.30 | 0.74 | 0.00 |
| birth | 11 | 11 | 0.91 | 0.27 | 0.80 | 0.09 |
| marriage | 13 | 13 | 0.85 | 0.25 | 0.72 | 0.00 |
| power_of_attorney | 8 | 8 | 1.00 | 0.43 | 1.00 | 0.00 |
| consulate (Rotterdam) | 14 | 4 | 1.00 | 0.18 | 0.62 | 0.00 |
| nationality | 8 | 1 (multi) | not measurable | | | |
| divorce_civil_status | 13 | 0 | not measurable | | | |
| legalisation | 11 | 0 | not measurable | | | |
| attestations | 7 | 0 | not measurable | | | |
| death_repatriation | 12 | 0 | not measurable | | | |

Multi-service questions count once per service.

### 2.3 Per question type (primary run)

| Type | Questions | Answerable | Recall@6 | All-expected@6 | MRR | Note |
|---|---|---|---|---|---|---|
| T topic | 67 | 35 | 0.97 | 0.97 | 0.90 | |
| S synonym or official term | 29 | 17 | **0.82** | 0.82 | **0.58** | Weakest type; official terms rank low |
| Y spelling mistake or variant | 5 | 5 | 1.00 | 1.00 | 1.00 | Small sample; the mistakes were caught by stemming, the `simple` vector or the term table |
| F fee or fact | 5 | 5 | 1.00 | 1.00 | 1.00 | Search only; fact lookups were not part of this run |
| C consulate-specific | 14 | 4 | 1.00 | 1.00 | 0.62 | Only Rotterdam answerable |
| M several services | 6 | 6 | 1.00 | **0.67** | 1.00 | 2 of 6 miss one of the services |
| D Darija, Latin script | 20 | 13 | 0.92 | 0.92 | 0.88 | |
| N out of scope | 7 | - | - | - | - | See 2.5 |

### 2.4 Consulates

| Run | Consulate questions | Answerable (Rotterdam) | Wrong-consulate questions |
|---|---|---|---|
| No filter | 14 | 4 | **9 of 10** questions about Amsterdam, Utrecht or 's-Hertogenbosch returned the Rotterdam item |
| Filter set | 14 | 4 | **0** |

The filter works. Without it, the search does not use a consulate name in
the question, so the only consulate-scoped item is returned for any
consulate.

### 2.5 Noise: questions that should find nothing

| Group | Questions | With any result | With at least one full (non-partial) match |
|---|---|---|---|
| Out of scope (N) | 7 | 7 | 0 |
| No test item for the service or consulate | 60 | 48 | 16 |
| Together | 67 | 55 | **16** |

- Every out-of-scope question returned 2 to 6 results, all marked
  `partial` by the any-word fallback. By the plan's definition ("zero
  results or only partial matches") the correct no-answer rate is 7/7, but
  a user still sees a list of unrelated items.
- For questions about services without a test item, 48 of 60 returned
  results and 16 of the 67 no-answer questions returned at least one full
  match: common words ("consulaat", "consulat", "القنصلية", "marokko")
  match every item.

### 2.6 Stale content, language detection, latency

- **Withdrawn leak: 0.** The withdrawn item `fixture.eval.old-consular-card`
  was never returned.
- **Detected query language** (primary run): Arabic questions 36/36 `ar`;
  Dutch 31 `nl`, 9 undetermined; French 25 `fr`, 8 undetermined, 3 `nl`;
  Darija 18 `ar`, 8 `fr`, 3 `en`, 9 undetermined. Darija is never
  detected as such (there is no `ary` query language; by design, K-D3).
- **Latency** (laptop, local database, not a production figure): median
  47 ms, p95 69 ms, max 125 ms; all within the 200 ms statement timeout.

### 2.7 Misses

| ID | Question | Expected | Returned | Probable cause |
|---|---|---|---|---|
| ar-14 | شهادة العزوبة | marriage | cnie, consular_registration | The official term for the certificate of single status is not in the marriage item or the term table |
| ary-09 | zadat lia bent kifach nsjjelha | birth | nothing | Latin-script Darija verbs (zad, sjjel) not in the term table |
| ary-23 | بغيت ندير لاكارط | cnie | nothing | Darija loanword لاكارط (la carte) not in the term table |
| ary-24 | لاكارط ديالي سالات | cnie | nothing | Same |
| ary-28 | العدول فالقنصلية | marriage | cnie, consular_registration | العدول not in the marriage item; the Darija proclitic فـ glued to القنصلية |
| nl-38 | kind geboren paspoort en inschrijving regelen | birth, passport, consular_registration | birth, passport (no registration) | "inschrijving" does not reach the consular-card item |
| ary-37 | الباسبور ولاكارط بجوج | passport, cnie | passport (no cnie) | لاكارط, and the conjunction و glued to it |

## 3. Findings per category

1. **Dutch and French**: recall is complete on this corpus, but every
   result list is padded by the any-word fallback; precision is low.
2. **Arabic (MSA)**: one miss on an official term; ranking (MRR 0.78) is
   weaker than Dutch.
3. **Darija**: Latin script works reasonably thanks to the six fixture
   transliteration terms; Arabic-script Darija fails on French loanwords
   (لاكارط) and on glued proclitics (فـ, و, لـ) that Arabic normalisation
   does not split.
4. **Synonyms and official terms**: the weakest question type in every
   language (recall 0.82, MRR 0.58). The term table has 39 fixture entries.
5. **Spelling mistakes**: the five Y questions all succeeded; the sample is
   too small to conclude that typo tolerance is good (P3-R7 still applies:
   no fuzzy matching on item text).
6. **Consulate questions**: correct with the filter; wrong without it. The
   web search page defaults the filter to the profile consulate, so the
   risk is a user asking about a consulate other than their own.
7. **Multi-service questions**: the top 6 usually holds the first service;
   a second or third service is missed in a third of the cases.
8. **Out-of-scope and uncovered questions**: the any-word fallback always
   returns something. This is the biggest quality problem for users and
   for the later assistant, which would receive unrelated evidence.

## 4. Recommended improvements (within ADR-0007)

Ordered by expected effect. Each needs owner approval as part of its work
package; none was implemented.

| # | Improvement | Package | Expected effect |
|---|---|---|---|
| 1 | Limit the any-word fallback: skip it when the only matching words are common domain words (consulaat, marokko, القنصلية, ...), cap partial results at 3, and label them "no direct match" in the UI | KB-3 | Precision@6 and out-of-scope behaviour |
| 2 | Darija term list in both scripts, including French loanwords (لاكارط, la carte, l-passport) and common verbs | KB-3 (K-D3) | Darija recall and no-result rate |
| 3 | Split Darija and Arabic proclitics (فـ, و, بـ, لـ) on query words that do not match as a whole, in `kn_normalise_arabic` or the query parser | KB-3 | Arabic-script Darija recall |
| 4 | Official-term synonyms per service (célibat, adoul, exequatur, immatriculation, apostille) in nl/fr/ar | KB-3 | Synonym recall and MRR |
| 5 | Consulate-name hint from the query (Amsterdam, أمستردام, Utrecht, ...) applied as a filter or a boost | KB-3 | Wrong-consulate rate without filter |
| 6 | Service key on items and a service filter | KB-2 (K-D2) | Measurable precision per service; better multi-service results |
| 7 | Test items for the five uncovered services and three consulates | KB-1 remainder | Makes the missing 60 questions measurable |
| 8 | Consulate services attribute | KB-4 | Consulate questions about services |

## 5. What this baseline cannot show

| Not measurable or not representative | Why | Needed |
|---|---|---|
| Recall and precision for divorce and civil status, nationality, legalisation, attestations, death and repatriation (60 questions) | No test item exists for these services | Extend the fixture corpus (KB-1 remainder) |
| Consulate questions for Amsterdam, Utrecht, 's-Hertogenbosch | Only Rotterdam has a test item and consulate data | Fixtures for the other three (KB-1 remainder, KB-4) |
| Realistic precision | One item per topic: the best possible precision for a question with 6 results is 1/6; with real content several items per service compete | Real content; service key (KB-2) |
| Realistic recall | 9 items: few competitors, so recall is optimistic | Real content |
| Fact lookups and fee answers | Not part of this run; the existing 8 fact cases are covered by the integration test | Unchanged |
| Expired-content ranking | Only one withdrawn item; no expired item competes on the same topic in this corpus | Fixtures with expired and current items per service |
| Source-card correctness | Not checked in this run; source cards are built from the register by code that the existing integration tests cover | Add the metric to `evaluation.py` (KB-1 remainder) |
| Typo tolerance | 5 questions only | More Y questions per language |
| Native correctness of the Arabic and Darija questions | Questions not yet reviewed by native speakers (P2-F5) | Native review before these numbers gate a release |
| Production latency | Laptop and local database | Measure in the target environment |

### Missing test data, explicitly

- Test items: divorce and civil status, nationality, legalisation,
  attestations, death and repatriation (0 of 5 present).
- Consulates: Amsterdam, Utrecht, 's-Hertogenbosch (0 of 3 present).
- Competing items per service (current, expired, withdrawn).
- Darija terms: 6 in the fixture corpus against a target of about 150.
- The 150 questions as a machine-readable golden file in the repository
  format (today they exist only in the evaluation plan).

## 6. KB-1 status

**Partially complete.** Done: baseline measured on the existing corpus with
all 150 questions, per language, per service and per question type, with
the limits above. Not done (each needs a code or fixture change and owner
approval): the new metrics in `evaluation.py`, the extended fixture corpus,
the golden file with 150 questions, and native review of the Arabic and
Darija questions.
