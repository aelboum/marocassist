# Content governance

Status: 2026-12-09. Design only. It builds on, and does not change,
`docs/phase-3/CONTENT_RIGHTS_AND_PROVENANCE.md` (rights, lifecycle),
`docs/runbooks/KNOWLEDGE_EDITING.md` (editor runbook) and decisions P3-D2
(content as files with pull-request review), P3-D3, P3-D6 and P3-D10.

## 1. Publication gate (unchanged, not bypassable)

Real content is published only when **all** of these hold:

| # | Condition | Decision | State 2026-12-09 |
|---|---|---|---|
| G1 | Second, independent content reviewer appointed | P3-D3 | open |
| G2 | Editorial tenant created and `MAROCASSIST_EDITORIAL_TENANT_ID` set | P3-D10 | open |
| G3 | Legal answers Q-K1, Q-K2, Q-K5, Q-K6 | P3-D12 | open |
| G4 | Branch protection on `main` and `CODEOWNERS` for `knowledge/` | P2-F7 | open |
| G5 | Each item passed four-eyes review and the loader's validation | P3-D2 | enforced by code |

Technical work and tests continue with fixtures in the meantime.

**Finding K-G1 (important).** The repository is public. A real draft
committed to `knowledge/`, or opened as a pull request, is public at that
moment, before any gate. Until G1 to G4 are met, real drafts must stay in a
private workspace chosen by the owner (decision K-D1), not in this
repository, not in a pull request and not in an issue.

## 2. Roles

| Role | Does | May not |
|---|---|---|
| Author (editor) | Researches the official source, writes the explanation in their own words, registers facts and sources, proposes the review date | Approve their own work |
| Content reviewer (second, independent; P3-D3) | Checks every fact against the cited source on the review day, checks paraphrase and rights class, approves | Be the author; approve an item they translated |
| Translator | Writes a French, Arabic or Darija version from the approved Dutch text | Change facts, amounts, deadlines, document names or steps |
| Translation reviewer | Native-level reviewer who compares the translation with the approved source text | Be the translator |
| Owner | Appoints people, decides rights questions, approves withdrawals of whole services | - |
| Legal counsel | Answers Q-K questions; reviews disclaimers | - |

Handles in the manifest stay self-declared until CODEOWNERS (G4) ties them to
GitHub accounts (P3-R4).

## 3. Knowledge entry

Every entry has the fields below. "Exists" refers to the current schema
(`content.schema.json`, `content.py`, migration `0003`).

| Field | Meaning | Exists |
|---|---|---|
| Unique ID | Stable `item_id` (for example `procedure.passport.renewal`) | yes |
| Service | Service key from the closed list in `services.json` (`passport`, `cnie`, `consular_registration`, `birth`, `marriage`, `civil_status`, `nationality`, `legalisation`, `power_of_attorney`, `attestations`, `death_repatriation`, `kafala`, `general`) | yes (KB-2) |
| Consulate | Scope: country NL or one consulate code | yes (scope) |
| Language | One text per language: nl, fr, ar (and ary if K-D3 is accepted) | yes for nl/fr/ar/en; ary no |
| Content type | `procedure`, `explanation`, `faq`; per text, optional `requirements` (documents with conditions) and `steps`, the same structure in every language | yes (KB-2) |
| Own explanation | Body text in the editor's own words | yes |
| Facts | Typed values (fee, deadline, validity, age limit) with unit, scope and validity window | yes |
| Source references | Citations with locator to registered sources | yes |
| Rights status | Rights class R1-R6 on the item; licence and allowed uses on the source | yes |
| Author | Manifest author handle | yes |
| Reviewer | Manifest approver handle, differs from author | yes |
| Translation reviewer | Separate approver per translated text | **no** (gap KB-5) |
| Source language | Which text the translation was made from | **no** (gap KB-5) |
| Last verification date | `verified_at` per text, per fact, per consulate attribute | yes |
| Next check date | `review_due_at`, at most the base date plus the interval | yes |
| Publication status | Item: published / expired / withdrawn; text: published / pending_review | yes |

## 4. Review intervals (P3-D6, enforced by the loader)

| Content | Interval | Code |
|---|---|---|
| Fees (`fee.*` facts) | 90 days | `validate.py:306-313` |
| Procedures and FAQs | 180 days | `validate.py:55-60` |
| Own explanations | 365 days | `validate.py:55-60` |
| Opening hours | 90 days | `validate.py:55-60` |
| Other facts, sources, other consulate attributes | 180 days | `validate.py:55-60` |

**Earlier review on known change.** The interval is a maximum. An editor
sets an earlier `review_due_at` when a change is announced:

| Trigger | Affected content | Action |
|---|---|---|
| Moroccan Finance Law (published each year around January) | All `fee.*` facts | Review by 15 January |
| Announced consular reform or new portal | Procedures of the affected services | Review within 14 days of the announcement |
| Report "outdated" or "incorrect" from users (`knowledge_reports`) | The reported item | Triage within 7 days via the daily review report |
| Source page changed (manual check; automated detection stays off, P3-D4) | Items citing that source | Review within 14 days |
| Consulate moves or changes contact details | Consulate attributes | Review immediately; mark `pending_review` until confirmed |

## 5. Workflow

1. **Source first.** The author opens the official page in a browser,
   records URL, title, date read and claims in the source register.
2. **Draft** in the private workspace (K-G1) in Dutch.
3. **Self-check** with the loader dry run (`--dry-run`), which validates
   schema, rights, intervals and four-eyes fields without a database.
4. **Content review** by the second reviewer on the source, on the same
   content version. Corrections go back to the author.
5. **Translation** from the approved Dutch text; facts are referenced, not
   retyped (see [MULTILINGUAL_STRATEGY](MULTILINGUAL_STRATEGY.md)).
6. **Translation review** by a different person.
7. **Release** (only after G1 to G4): a pull request to `knowledge/`,
   required CODEOWNERS approval, CI dry run, merge, deploy-time loader run.
   The loader writes an audit row in the editorial tenant.
8. **Keep current** through the daily review report and the triggers in
   section 4.

## 6. Withdrawal and correction

| Situation | Action | User sees |
|---|---|---|
| Fact wrong | Set the fact to `withdrawn`, publish a corrected fact with a new validity window; review within 24 hours | The corrected value; the old value is no longer shown |
| Procedure outdated, replacement ready | Old item `withdrawn` with `superseded_by` | A link to the new item |
| Procedure outdated, no replacement | Item `withdrawn` | No result; the "under review" notice where the item was linked |
| Review date passed | Nothing to do: expiry is computed at read time | Item shown with an "expired" notice and lower rank (existing behaviour) |
| Rights problem (complaint or legal answer) | Item `withdrawn` the same day; owner informed | No result |
| Consulate attribute disputed | Attribute back to `pending_review` | "Not verified, check the official source" |

Every withdrawal is a reviewed pull request and leaves a loader audit row.
Emergency withdrawal (rights or safety) may be approved by the owner alone;
the second reviewer confirms afterwards within 2 working days.

## 7. Decisions needed

| ID | Decision | Recommendation |
|---|---|---|
| K-D1 | Where real drafts live before G1 to G4 | A private repository or private document store controlled by the owner; never this public repository |
| K-D2 | Add service key, `requirements` and `steps` structure to the content model | Yes (KB-2); needs a migration and a schema change |
| K-D5 | Separate translation reviewer and source-language link | Yes (KB-5) |
