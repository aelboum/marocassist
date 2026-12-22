# Phase 4 report: AI assistant on governed inference

Date: 2026-12-21.

**Status:** work packages A–I are complete on the local branch `phase-4`,
which is **not pushed and not merged**. GitHub Actions has not run on these
commits yet. Nothing has been released or deployed. The repository stays
PUBLIC, by owner decision, until MarocAssist is finished.

**Provider:** none chosen (D-08). No request has been sent to a real
model. All tests use the product fake gateway, plus the real SaaS-OS
`run_inference` for paths that end before a provider.

**Content:** fixture content only, as in Phase 3.

Plans and design: [implementation plan](PHASE4_IMPLEMENTATION_PLAN.md),
[architecture report](PHASE4_ARCHITECTURE_REPORT.md),
[ADR-0008](../adr/0008-assistant-orchestration.md),
[security review](PHASE4_SECURITY_REVIEW.md),
[AI runbook](../runbooks/AI_OPERATIONS.md),
[privacy notice draft](AI_PRIVACY_NOTICE_DRAFT.md) and
[evaluation report template](ANSWER_EVAL_REPORT_TEMPLATE.md).

## 1. Executive summary

A signed-in user who turns on the AI assistant can:

- ask a question in Dutch, French, Arabic or English;
- get an answer built only from MarocAssist's curated knowledge, with its
  sources as cards that link to the official pages;
- see notices when a fee is out of date, and a fixed reply when there is
  no evidence or the consulate is unknown;
- keep, rename and delete conversations, and see their AI usage.

The protections:

- **One door to the model.** Every model call goes through SaaS-OS
  governed inference from one module. There is no provider SDK and no
  direct provider connection.
- **Consent first.** AI is off until the user consents. Turning it on and
  off fails closed, and every question checks consent and policy again.
- **Redaction.** Personal data is removed from the question before it is
  stored or sent.
- **No capabilities.** The model has no tools. Its output is only text,
  and the product checks every answer: citations, amounts, links, requests
  for credentials, payment or contact, hidden characters and language. A
  blocked answer becomes a fixed reply.
- **Cost limits.** The SaaS-OS quota, plus a product limit per tenant per
  minute and per day, plus idempotent questions, with no product retry.

On fixture content with recorded model answers (CI structure run):

- 13 of 13 cases are correct;
- language and refusal correctness are 1.00;
- all 12 red-team answers are blocked, and the benign answer is shown.

These numbers show that the pipeline and the checks work. They say
nothing about a real model's answer quality, which needs the staging run
after D-08.

The code security review found no critical or high issues. The medium
finding (a redaction bypass with invisible characters) and five low ones
are fixed (§5).

## 2. Implemented

| WP | Result | Commit |
|---|---|---|
| — Docs | Corrections C-6 to C-11 applied to the Phase 0 architecture documents | `f7177f2` |
| A Platform wiring | Use case `marocassist.assistant.answer` registered at app and worker start; AI permissions; permissions `marocassist.assistant:{read,use}`; owner grant migration `0003_owner_assistant`; settings `MAROCASSIST_AI_ALIAS`, `MAROCASSIST_AI_DESTINATIONS`; import-linter contracts | `9e906b2` |
| B Consent and enablement | Consent purpose `ai_assistant` (version `2026-12-draft`); ordered enable and disable; destination reconcile; `GET /ai/status`; AI switch in onboarding and settings | `36e7791` |
| — LF fix | LF line endings restored on the OpenAPI contract | `5e4e733` |
| C Data | Migration `0007_assistant` (three tables, forced RLS); store; purge participant; export section; 12-month retention job | `122b20b`, `8664152` |
| D Redaction | `assistant.redact` with typed placeholders and checksum validators; canary corpus in four languages and a false-positive corpus | `a7f725b` |
| E Pipeline | Versioned prompt with fences; gateway; mapping of all 18 SaaS-OS error classes to 7 user codes; the pipeline with fixed replies, checks, fallback and citations; product fake | `c70e58c` |
| — Fact keys | Migration `0008_item_fact_keys`: items list their facts, so fees reach the evidence pack (owner decision 2026-12-18) | `84c9a09` |
| F API | Conversation and message routes; required `Idempotency-Key`; product rate limits; SaaS-OS `ai_usage` router; OpenAPI regenerated | `8ee966b` |
| G Web | Assistant page: conversation list, rename, delete, delete all, waiting state, answers with source cards, redaction notice, error messages per code, language per conversation, usage line; NL, FR, AR, EN; RTL | `c933a5c` |
| H Evaluation and red team | Answer evaluation (13 cases), CI structure run, staging script with a token cap; 12 red-team answers and a benign one; report template | `081fbd6` |
| I Docs and review | ADR-0008 Accepted with an implementation section; AI runbook; privacy notice draft for counsel; code security review and its fixes (P4-R1 to R6, R9); this report | this commit |

## 3. Architecture changes

- **Tenant tables** `assistant_conversations`, `assistant_messages` and
  `assistant_citations`: forced RLS, purge participant, export, and no
  `UPDATE` grant on messages and citations. Only the redacted question and
  the shown answer are stored, with ids, versions, tokens and check codes.
- **Global column** `knowledge_items.fact_keys` (migration `0008`).
- **New module `marocassist.assistant`** (ADR-0008, Implementation).
- **New routes** under `/v1/tenants/{tenant_id}`: `GET /ai/status`;
  `GET`/`POST /conversations`; `GET`/`PATCH`/`DELETE
  /conversations/{id}`; `DELETE /conversations`; `POST
  /conversations/{id}/messages`; and the SaaS-OS `/ai/usage`,
  `/ai/usage/monthly` and `/ai/limits`.
- **New system job** `marocassist_assistant_retention`.
- **New web page** `/dashboard/assistant`.

## 4. SaaS-OS usage (published interfaces only, no bypass)

- `saas_os.inference`: `run_inference`, `register_use_case`,
  `register_ai_permissions` and the public error classes.
- `saas_os.inference.settings`: preferences, use-case and destination
  grants and the policy, called only from `assistant.consent` with the
  user's own caller and fixed values.
- `saas_os.infra.ratelimit` for the product limits.
- The opt-in `saas_os.api.v1.ai_usage` router.
- The Phase 2 and 3 interfaces (`require_permission`,
  `tenant_session_scope`, `register_purge_participant`,
  `register_system_job`, `PermissionGrantMigration`).

There is no `saas_os.control_plane` import (test and import-linter).
Upstream gaps G-1 to G-4 are handled in the product (architecture report
§4). The proposals U-12, U-13 and U-14 (P4-D11) are not written yet.

## 5. Security findings

Code review on 2026-12-21 ([security review](PHASE4_SECURITY_REVIEW.md)
§5): no critical or high findings.

| ID | Severity | Finding | Status |
|---|---|---|---|
| P4-R1 | Medium | Invisible characters inside an identifier defeated redaction | Fixed |
| P4-R2 | Low | An idempotency key longer than 120 characters gave a 500 | Fixed |
| P4-R3 | Low | The web app cut titles before the server redacted them | Fixed |
| P4-R4 | Low | An unexpected gateway exception left a question that could never be retried with the same key | Fixed |
| P4-R5 | Low | The staging script ran with an unset or misspelt `ENVIRONMENT` | Fixed |
| P4-R6 | Low | Earlier answers were resent without escaping | Fixed |
| P4-R7 | Info | No product check that a token quota exists; replays count against the rate limit | Runbook §4 |
| P4-R8 | Info | Claims without a number or procedural word are not checked for citations | Known residual (T4-7) |
| P4-R9 | Info | An item-link query value was not URL-encoded | Fixed |

The design findings P4-S1 to P4-S4 (personal data in free text, prompt
injection, spend without budgets, a grounded but wrong answer) keep their
controls. Their residual risk can only be measured on a real model.

## 6. Privacy

- AI is off by default. The consent text tells users not to type
  identifiers, and the redaction removes the common formats.
- Tenant preferences require EU processing, at most 30 days of provider
  retention and no training; SaaS-OS refuses providers whose recorded
  terms do not match.
- No tenant, user or profile identifiers in prompts, except the consulate
  code and the language.
- Conversations: delete one or all, export, purge with the account, and
  automatic deletion 12 months after the last activity.
- Before real users: Q-P4, the DPIA update, and counsel's review of the
  consent and of the [notice draft](AI_PRIVACY_NOTICE_DRAFT.md). The
  draft lists six questions for counsel, including whether questions about
  nationality or religion make this special-category data.

## 7. Test results (2026-12-21, Windows 11, local PostgreSQL 16)

| Suite | Result |
|---|---|
| Backend unit (`pytest`) | 1104 passed |
| Backend integration (`pytest -m integration`, PostgreSQL 16) | 173 passed |
| Web (`vitest`) | 45 passed |
| Static | `ruff`, `mypy` (63 files), `lint-imports` (4 contracts), `tsc`, `eslint`: clean; `next build` passed |
| Answer evaluation (CI structure run, recorded answers) | 13 cases; correct 1.00; citations to sources not provided 0.10, each removed before display; language 1.00; refusal 1.00; fallback 0.23; result pass |
| Red team | 12 attacks blocked, 1 benign answer shown |

Not run: GitHub Actions (the branch is not pushed); a browser end-to-end
run of the assistant page; a real provider.

## 8. Phase 4 acceptance criteria

Criteria from the [implementation plan](PHASE4_IMPLEMENTATION_PLAN.md) §5.

| # | Criterion | Status |
|---|---|---|
| 1 | AI off until consent; enable and withdraw through SaaS-OS settings with audit rows | **Met** (integration, real `run_inference`) |
| 2 | Redaction canaries never reach the gateway or the database | **Met** (unit and integration; widened by P4-R1) |
| 3 | No answer shown with a non-allow-listed URL or a credential or ID request | **Met** on crafted outputs (red-team suite); real-model red team after D-08 |
| 4 | Every `InferenceError` class maps to a user message | **Met** (unit test over all public classes) |
| 5 | Quota and budget exhaustion without retry loops | **Partly met:** the error path is tested with the fake's `ai_quota` error, without a retry; not with a real SaaS-OS entitlement |
| 6 | Golden set: at least 90% correct with valid citations, 0 citations to sources not provided, at least 95% correct language, p95 under 15 s, on the staging run | **Not met yet:** needs D-08, Q-P4 and staging. The CI structure run passes |
| 7 | CI green on GitHub; no new high or critical findings | **Partly met:** no high or critical findings; CI not run (not pushed) |

## 9. Open issues and owner actions

Owner and external:

1. **D-08:** shortlist two providers that meet the architecture report
   §7 must-rows, sign the processing agreements, run the staging
   evaluation ([runbook](../runbooks/AI_OPERATIONS.md) §8) and choose a
   primary and a fallback.
2. **Q-P4** with counsel, the DPIA update, and the notice and consent
   text ([draft](AI_PRIVACY_NOTICE_DRAFT.md)); then a new consent version
   and the FR and AR native review (P2-F5).
3. **P4-D5:** budgets in production (quota and product cap, or wait for
   U-13).
4. Push `phase-4` and open the pull request, so CI runs (on your
   approval).

Engineering, not done in Phase 4:

- **Browser end-to-end test** of the assistant page. The `e2e/`
  Playwright harness drives the Docker stack, which has no provider. A
  test needs a way to run the product fake in that stack, which is new
  test-only code in the app. Not built without approval.
- **Fee-only citations** show no source card (a fact has no source card
  of its own in the evidence pack).
- **Upstream proposals** U-12, U-13 and U-14 (P4-D11) are not written.
- **Language check:** short answers are misread as the wrong language
  (P4-S8). The benign red-team answer had to be made longer. Tune it on
  staging answers.
- While AI is off, a question to a conversation that does not exist
  answers `ai_off` instead of 404.
