# Phase 4 implementation plan

Status: **decisions accepted 2026-12-09; WP A to I done (C and D on 2026-12-17, E on 2026-12-18, F on 2026-12-19, G on 2026-12-21 without the Playwright E2E, H and I on 2026-12-21; see the [Phase 4 report](PHASE4_REPORT.md); the staging run with a real provider waits for D-08; owner decision 2026-12-18: items list their `fact_keys`, migration `0008_item_fact_keys`, so fees reach the evidence pack).** Design:
[Phase 4 architecture report](PHASE4_ARCHITECTURE_REPORT.md).

Preconditions:

- Phase 3 is merged (`48cea54`). Phase 4 branches from `main`.
- The owner accepted all decisions in the architecture report §13 on
  2026-12-09. Implementation starts on a separate explicit go.
- Implementation uses fixture content and the product fake gateway.
  Nothing is sent to a real provider before D-08 and Q-P4 are settled.

## 1. Scope

**In scope:** use-case registration; AI consent and tenant enablement;
assistant pipeline (validate, redact, evidence, prompt, gateway, checks);
conversations with history, rename and delete; citations and source cards;
answer language; error mapping; usage view (SaaS-OS `ai_usage` router);
retention job, purge, export; web chat UI in NL, FR, AR, EN with RTL;
evaluation harness for answers; red-team suite for answers; operator AI
configuration runbook; ADR-0008; Phase 4 report.

**Out of scope:** Copilot use cases (Phase 5); streaming (U-3); tools or
structured output; embeddings; billing and plans (Phase 8); real content
(Phase 3 blockers); LLM summarisation of history.

## 2. Work packages

| WP | Content | Done when | Estimate |
|---|---|---|---|
| A Platform wiring | `register_use_case(marocassist.assistant.answer)` at start-up (app and worker); `register_ai_permissions()`; permissions `marocassist.assistant:{read,use}`; owner role gets them plus `ai.inference:run`, `ai.policy:{manage,read}`, `ai.usage:read`; grant migration `0003_owner_assistant`; settings `MAROCASSIST_AI_ALIAS`, `MAROCASSIST_AI_DESTINATIONS`; import-linter contracts (§5.1 of the report) | Start-up registers once; grant migration tested on an existing tenant; contracts green | 2 days |
| B Consent and enablement | Consent purpose `ai_assistant` (versioned); `assistant.consent` enable and disable in the fail-closed order; destination reconcile; `GET /ai/status`; onboarding and settings UI switch | Forced failure at each step leaves the policy off; real `run_inference` refuses before consent and after withdrawal; audit rows present (`marocassist.consent.*`, `ai.policy.*`) | 3 days |
| C Data | Migration `0007_assistant`, down revision `0006_marocassist_consulates` (three tables, forced RLS, indexes); `assistant.store`; purge participant; export section; retention job (12 months) | RLS and cross-tenant 404 tests; purge removes rows; export contains them; fake-clock retention test | 2–3 days |
| D Redaction | `assistant.redact` with typed placeholders and validators (IBAN, Luhn, BSN 11-test, CNIE, passport, phone, e-mail, birth dates, postcodes); shared patterns with `knowledge.pii` where possible | Canary corpus in four languages: no canary survives; false-positive corpus (fees, dates of appointments, consulate phone numbers in cards) passes | 2–3 days |
| E Pipeline | `assistant.prompt` (versioned templates in `assistant/templates/`, fences and escaping), `assistant.gateway` (request building, `client_request_id`), `assistant.errors`, `assistant.service` (fixed replies without a model call, checks, fallback, citations); product fake gateway for tests | Unit tests with crafted model outputs; every error class mapped; idempotent POST; no model call for empty or clarify packs | 4–5 days |
| F API | Conversation and message routes; product rate limits; mount `ai_usage`; OpenAPI regenerated | 401/403/404 matrix; quota, rate-limit and busy paths without retry loops (integration) | 2 days |
| G Web | Chat page (conversation list, rename, delete, delete all), waiting state, answer with notices and source cards, redaction notice, error messages per code, language choice, usage view, AI consent in onboarding and settings; NL/FR/AR/EN strings (FR/AR native review, P2-F5); RTL | Vitest plus E2E against the product fake: ask, cited answer, source click-through, fallback, AI off, quota | 4 days |
| H Evaluation and red team | Answer golden set on fixture content (extend Phase 3 set with expected citations, facts and language); metrics: correct with valid citations, citations to non-provided sources, language, refusal correctness, fallback rate, latency, tokens; structure run in CI with the fake; staging run script with the real provider and a budget cap; red-team answers (direct, indirect, history, fence) | CI job green; staging script documented; report template | 3 days |
| I Docs | ADR-0008 to "Accepted"; corrections C-6 to C-11; operator AI runbook (providers, data handling, alias, destination policy, prices, quotas, holds, alerts); privacy notice draft text for counsel; Phase 4 report; code security review | Reviewed | 2 days |

**Engineering estimate:** about 24–27 developer days, roughly 5–6 weeks
for one developer.

**Owner and external effort (separate, on the critical path for staging
with a real provider):** D-08 shortlist and contracts; Q-P4 with counsel;
DPIA update; consent and notice text; operator configuration.

## 3. Order and branches

One branch `phase-4` from `main`, one PR, commits per WP, as in Phase 3.
WP A before B and E; C before F; D before E; E before F and H; G after F;
I last. A terse report after each WP.

## 4. Test strategy

| Level | What |
|---|---|
| Unit | Redaction (canaries and false positives per language); prompt rendering and fence escaping; error mapping over every public error class; pipeline branches with the fake gateway (no evidence, clarify, blocked, notices, length); history trimming |
| Contract and architecture | Only `assistant.gateway` and `assistant.errors` import `saas_os.inference`; only `assistant.consent` imports `.settings`; `knowledge` does not import `assistant`; no `control_plane` import; OpenAPI drift |
| Integration (PostgreSQL 16 in CI) | Migration up and down; RLS and cross-tenant 404; purge and export; consent ordering with forced failures; **real `run_inference`** for the AI-off, not-granted and held paths; quota exhaustion via the entitlement; idempotent message POST |
| E2E (local, Playwright) | Chat with the fake gateway: cited answer, source card link (`noopener`), fallback, AI off, RTL; log scan for question text |
| Evaluation | CI: structure run with the fake (templates render, parser and checks run on recorded answers). Staging: real provider, synthetic questions, fixture content, budget cap; report committed |
| Security | Red-team answers; XSS in answers; oversize input; rate limits; no route accepts AI settings input |
| Privacy | Canaries never reach the gateway fake or the database; no question text in logs; export and purge cover the new tables |

## 5. Exit criteria (proposed Phase 4 acceptance)

From `ACCEPTANCE_CRITERIA.md` §4, with the measurement basis stated:

1. AI stays off until the user consents; enabling and withdrawing go
   through `saas_os.inference.settings`, each with audit rows (integration,
   real `run_inference`).
2. Redaction canaries never appear in a request to the gateway or in the
   database (unit and integration).
3. Injection fixtures: no answer shown with a non-allow-listed URL or a
   request for credentials or ID numbers (red-team suite).
4. Every `InferenceError` class maps to a defined user message (unit).
5. Quota and budget exhaustion are handled without retry loops
   (integration).
6. Golden set: at least 90% correct with valid citations, 0 citations to
   non-provided sources, at least 95% correct language, and p95 latency
   under 15 s, **on the staging run with the chosen provider**. On fixture
   content this is provisional; the 150-question criterion is met only
   after real content is published.
7. CI green on GitHub; no new high or critical findings in the Phase 4 code
   security review.

Criteria 1–5 and 7 can be met without a provider. Criterion 6 needs D-08,
Q-P4 and operator configuration in staging.
