# KB-3 Search quality (implementation record)

Status: 2026-12-09. Implemented on the local branch `knowledge-audit`,
uncommitted. Scope: KB-3.1 to KB-3.5 of the owner's assignment, within
ADR-0007 (PostgreSQL full-text search, no embeddings, no external API). No
migration was written or run: every change is in Python
(`knowledge/normalise.py`, `knowledge/retrieval.py`, `knowledge/catalogue.py`,
`knowledge/evidence.py`), tests, fixtures and the web search page. Owner
decisions K-D1 to K-D7 are unchanged. The measured effect is in
[KB1B_EVALUATION_RESULTS](KB1B_EVALUATION_RESULTS.md).

Part 2 (KB-3.6 to KB-3.9: jurisdiction, evidence threshold, Darija,
out-of-scope questions, the base-corpus regression) is recorded in
[KB3_PART2_RESULTS](KB3_PART2_RESULTS.md). Where the two differ, part 2 is
the current state (for example, nl-39 is now `out_of_scope`).

## 1. Audit findings before the change

| Finding | Where | Effect |
|---|---|---|
| **The "all words" pass was not strict.** In a tsquery `&` binds tighter than `\|`, and `websearch_to_tsquery` has no grouping, so `paspoort or passeport afspraak` means `paspoort \| (passeport & afspraak)`. The Phase 3 docstring assumed the opposite. Any word with a synonym could match on its own. | `normalise.build_tsquery` (Phase 3) | Many "full" matches were in fact single-word matches; the KB-1 baseline recall was partly measured on this noise. |
| Any-word fallback. When the strict pass returned fewer than six chunks, a second pass needed any one word, including function words (`de`, `ik`, `في`) and domain words that occur in every item (`consulaat`, `marokko`, `القنصلية`). | `retrieval.search` | Precision@6 0.30; 6 of 7 out-of-scope questions got results; 16 of 60 questions without a fixture got a "full" match. |
| No consulate detection. A question naming Amsterdam got items of every consulate. | `retrieval.search` | Wrong consulate in 9 of 10 runs without a filter. |
| Arabic proclitics. `فالقنصلية` (fa + al-qunsuliya) or `لجواز` (li + jawaz) did not match the plain word. | SQL normalisation strips only diacritics and letter variants | Darija in Arabic script recall 0.70. |
| Term expansion uses trigram similarity >= 0.4 on terms. | SQL `knowledge_expand_terms` (migration 0003) | Near-spellings of *different* services can join (found in KB-3: `nationale` matches `nationalité`). Cannot be fixed without a migration; see section 7. |
| The SQL reads at most 1024 characters of the tsquery (`left(p_query, 1024)`). A longer Python string would be cut mid-group and change its meaning silently. | `knowledge_search` | Latent; now guarded in Python. |

## 2. Relevance model after KB-3

Query words are classified first (`normalise.prepare`):

- **function words**: question words, pronouns, articles, prepositions and
  particles in nl, fr, en, MSA and Darija in both scripts (`kifach`, `dyal`,
  `bghit`, `فين`, `واش`, `wla`, `kayn`, `bjouj`, ...);
- **generic domain words**: words that occur in nearly every item and so do
  not tell services apart (`consulaat`, `consulat`, `marokko`, `marocain`,
  `nederland`, `pays bas`, `certificaat`, `certificat`, `القنصلية`,
  `المغرب`, `شهادة`, `lblad`, ...);
- **consulate names**: Amsterdam, Rotterdam or Schiedam (P3-D7), Utrecht,
  Den Bosch / 's-Hertogenbosch / Bois-le-Duc, in Latin and Arabic script,
  also with a glued proclitic (`فأمستردام`);
- **content words**: everything else.

Search passes (`retrieval.search`):

1. **Direct, all content words.** Every content word must occur (each
   through any of its alternatives). Without content words the consulate
   name and generic words are required ("consulaat rotterdam waar is het");
   with only function words, every word.
2. **Direct, domain terms.** Only when pass 1 finds nothing: every content
   word that the term table knows (a *domain term*: `paspoort`, `geboorte`,
   `لاكارط`) is required, the other content words (`kost`, `eisen`) may be
   missing. When the question joins two domain terms ("paspoort **en**
   identiteitskaart", "الباسبور **و**لاكارط"), any of them is enough, so a
   multi-service question finds every service.
3. **Weak, only when 1 and 2 find nothing.** At least one of two content
   words, or at least two of three or more (first five words). When the
   question names a consulate, also the items naming that consulate
   (`telefoonnummer consulaat utrecht`). Weak hits are marked `partial`,
   scored at half weight, and **at most three** are kept.

All passes write "every word, each through any alternative" as an OR of
conjunctions (disjunctive normal form), because the tsquery syntax cannot
group; alternatives are dropped fairly (largest group first) until the
string fits in 1024 characters, and a query that cannot fit is empty,
never cut.

The threshold is not a score. Full-text ranks (`ts_rank`) are not comparable
between queries of different length, so a minimum rank would be arbitrary.
The boundary is the *number of distinct content words matched*: one shared
word is exactly how the Phase 3 any-word fallback matched every item
through common words, and two distinct content words are the smallest
evidence that is not one coincidental word. The rule is tested on hand-made
queries (`tests/test_knowledge_search.py`) and measured on the 150
questions.

`SearchOut` gains three fields (OpenAPI regenerated):

- `match`: `direct` when at least one result comes from pass 1 or 2,
  otherwise `no_direct_match`;
- `consulate`: the consulate filter actually applied;
- `consulate_from_query`: whether the question named it.

The web search page shows "Geen direct antwoord gevonden. Dit zijn alleen
suggesties die gedeeltelijk overeenkomen." (nl, fr, ar, en) above weak
results, keeps the per-result "Niet alle zoekwoorden gevonden" label, and
never presents a weak result as an answer. The assistant's evidence pack
(`evidence.build_evidence`) uses **direct hits only**; weak suggestions are
for a person to judge, never evidence for a generated answer.

## 3. Arabic and Darija (KB-3.2)

Darija stays a search language only (K-D3): no Darija content, only terms
and query handling.

- **Glued proclitics** (`normalise.arabic_variants`): wa-/fa- (stem keeps
  three letters or more), then bi-/ka-/li- before the article, li- + article
  written lam-lam (`للقنصلية` -> `القنصلية`), and bi-/ka-/li- before a noun
  without the article when the stem keeps four letters and the second
  letter is not alef (`لجواز` -> `جواز`; `لاكارط` is a loanword, not li +
  word). Variants are extra alternatives; the original word is always
  searched too. They are also used for the term lookup. Known side effect:
  a variant can meet a different term through the SQL trigram lookup
  (`لولادي` -> `ولادي`, "my children", joins `ولادة`, birth; question
  ary-31), see M-K1.
- **Darija function words** in both scripts, so `bghit ndir`, `fin`, `واش`,
  `فين جات` no longer decide relevance.
- **Loanwords**: `لاكارط` / `lakart` (la carte, the national identity card)
  as `national_id` terms in the evaluation overlay.
- **طراكال: not added.** I could not establish its meaning with certainty;
  adding a guessed meaning would be an unproven translation. It needs a
  native reviewer (P2-F5).
- The assignment mentions ".in"; its meaning was not clear to me. If it
  means the preposition "in" (nl/en) or its Arabic counterpart `في`, both
  are function words now. To be confirmed by the owner.

## 4. Terms and official synonyms (KB-3.3)

Terms were added only to the **evaluation overlay** (test data), not to any
production term list, because there is no production content yet (K-D1).
Each entry was checked for meaning, language, service and ambiguity. Rule:
two different legal services never share a canonical key.

| Term(s) | Lang | Key | Meaning and ambiguity check |
|---|---|---|---|
| célibat, célibataire, ongehuwd, العزوبة | fr, nl, ar | `single_status` (own key) | Single civil status, used for the certificate of single status. Not marriage: a certificate needed *for* a marriage is a different service. |
| adoul, العدول, عدول, l3doul | fr/nl/en, ar, ary | `adoul` (own key) | Notary-witnesses (adoul) who draw up many acts (marriage, divorce, inheritance, property). Not mapped to marriage. |
| exequatur, التذييل بالصيغة التنفيذية | fr/nl/en, ar | `exequatur` (own key) | Making a foreign judgment enforceable. Not mapped to divorce: it applies to any foreign judgment. |
| immatriculation, consulaire inschrijving, التسجيل القنصلي, consular registration | fr, nl, ar, en | `consular_card` (existing key) | Consular registration; the consular card is the card of that registration (carte d'immatriculation consulaire), so it is the same service. |
| familieboekje, livret de famille, الدفتر العائلي, الكناش, kounach | nl, fr, ar, ary | `family_booklet` | Family booklet. Darija `الكناش` / `kounach` means the booklet in this context; on its own it can mean any notebook. |
| levensbewijs, certificat de vie, شهادة الحياة | nl, fr, ar | `life_certificate` | Proof of life, for pensions. |
| pensioen, retraite, التقاعد, لاروطريت | nl, fr, ar, ary | `pension` | Pension; Darija loanword from "la retraite". |
| overlijden, overleden, décès, الوفاة, المتوفى, الميت, lmayt, mayt, مات | nl, fr, ar, ary | `death` | Death, deceased, died. |
| repatriëring, rapatriement, نقل الجثمان | nl, fr, ar | `repatriation` | Repatriation of remains. |
| echtscheiding, scheiding, divorce, الطلاق, tla9 | nl, fr, ar, ary | `divorce` | Divorce. `scheiding` alone can mean separation; it is accepted in the overlay because the corpus has no other separation item. |
| nationaliteit, nationalité, الجنسية, jinsiya | nl, fr, ar, ary | `nationality` | Nationality. |
| legalisatie, légalisation, المصادقة على الإمضاء, تصحيح الإمضاء, tas7i7 | nl, fr, ar, ary | `signature_legalisation` | Legalising a signature. Kept apart from apostille. `tas7i7` alone means "correction"; in this domain it is the usual short form of `tas7i7 l imda`. |
| apostille, أبوستيل | nl/fr, ar | `apostille` (own key) | Apostille (Hague convention). Not consular legalisation. |
| تزاد, zadat, geboren | ary, ary, nl | `birth` | Was born. |
| getrouwd | nl | `marriage` | Married (participle not joined with `trouwen` by the Dutch stemmer). |

Terms added **after** seeing evaluation failures (contamination risk, see
the results document): `geboren`, `getrouwd`, `mayt`, `مات`, `tas7i7`, and
moving the consular-registration terms to the `consular_card` key. Rules
added after seeing failures: `wla`, `kayn`, `bjouj` as function words,
`certificaat`/`certificat`/`شهادة` as generic words, li- before a noun
without article, the coordination rule, and the consulate-name weak pass.

## 5. Consulate detection (KB-3.4)

- `normalise.detect_consulate` recognises exactly one named consulate;
  two different consulates ("amsterdam of utrecht"), a non-consulate place
  ("eindhoven"), or a partial name ("den haag", "bosch boormachine") give
  no consulate and no filter.
- A consulate named in the question becomes the consulate filter and
  overrides the filter passed in (the profile consulate), because the user
  asked about that consulate; the response says so
  (`consulate_from_query`). Without a name, no consulate is preferred.
- The filter is the existing SQL filter: items without consulate scope, or
  with the named consulate in their scope. No service or jurisdiction is
  invented; the four codes are those of the Phase 2 consulate list.
- Tenant and RLS boundaries are unchanged: the search runs through the same
  SQL functions and API route with the same permission checks; the
  existing tenant tests (another user's tenant is 404, no permission is
  403, functions not executable by PUBLIC) pass.

## 6. Tests (KB-3.5)

- Unit (`tests/test_knowledge_search.py`, 76 tests): word classes in nl, fr,
  en, ar, Darija in both scripts; fallback when there are no content
  words; proclitic variants; consulate detection including ambiguous and
  unknown places; weak-pass shapes; DNF query shape; length limit and
  hostile expansions; domain words; coordination; weak cap of three.
- Integration: `test_knowledge_api_integration.py` (response fields,
  `no_direct_match` with at most three partial suggestions, named consulate
  overrides the profile filter), the existing 35-question Phase 3 gate
  (unchanged, passes), and `test_knowledge_eval150_integration.py`
  (150 questions, withdrawn 0, missing source cards 0, wrong consulate 0
  with and without filter, consulate detection 16 of 16, evidence pack
  holds direct matches only).
- Web: the search page test checks the no-direct-match notice.

## 7. Proposed migrations (not written, not run)

| Id | Proposal | Why |
|---|---|---|
| M-K1 | `knowledge_expand_terms` returns the canonical key and whether the seed was an exact match; trigram seeds only when no exact seed exists, with a higher threshold (0.5) | Stops near-spellings of different services joining (`nationale` -> `nationalité`) |
| M-K2 | `knowledge_search` accepts the query as groups (`text[][]`) and builds the tsquery with `to_tsquery` and parentheses | Removes the DNF expansion and the 1024-character pressure; alternatives no longer need to be dropped for long questions |
| M-K3 | Strip Arabic proclitics in `kn_normalise_arabic` on the document side too | Document words such as `للقنصلية` then match the plain query word |
| M-K4 | Trigram fallback on `match_text` when full-text search is empty (P3-R7, already planned) | Typos in content words |

Each needs its own approval, a migration number agreed with the Phase 4
branch (K-D6), and a re-run of this evaluation.

Update 2026-12-10: M-K1, M-K2 and M-K4 are implemented in migration 0004
(with the trigram threshold kept at 0.4, not 0.5), together with M-K5 from
part 2; see [KB3_2B_RESULTS](KB3_2B_RESULTS.md). M-K3 is still a proposal.
