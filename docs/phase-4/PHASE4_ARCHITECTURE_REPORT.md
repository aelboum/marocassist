# Phase 4 architecture report: AI assistant

Date: 2026-11-23. Status: **design proposal; the owner accepted all
recommendations in §13 on 2026-12-09. Nothing is implemented;
implementation starts only on a separate explicit go.** Repository `aelboum/marocassist` (PUBLIC). Phase 3 is merged
into `main` (`48cea54`). SaaS-OS v0.15.0 is pinned at
`cdede956dd884fc816b234f1b546ce3b983b4efc`.

Companion documents:

- [ADR-0008: assistant orchestration](../adr/0008-assistant-orchestration.md)
- [Phase 4 security review (design)](PHASE4_SECURITY_REVIEW.md)
- [Phase 4 implementation plan](PHASE4_IMPLEMENTATION_PLAN.md)
- Inputs: [roadmap, Phase 4](../roadmap/PRODUCT_ROADMAP.md),
  [acceptance criteria §4](../roadmap/ACCEPTANCE_CRITERIA.md),
  [AI architecture](../architecture/AI_ARCHITECTURE.md) (Phase 0),
  [Phase 3 report](../phase-3/PHASE3_REPORT.md).

## 1. Summary

The assistant answers a user's question in their language, using only the
curated Phase 3 knowledge, with citations and source cards. It is built on
what exists:

1. **All model calls go through `saas_os.inference.run_inference`.** One
   product module (`assistant.gateway`) is the only caller. No provider SDK,
   no `control_plane` import, no direct provider connection anywhere.
2. **The Phase 3 evidence pack is the only knowledge the model sees.** It is
   classified `none`. The question and the conversation history are
   classified `tenant_data` and are redacted before they leave the product.
3. **The Phase 3 output checks decide what the user sees.** A blocked answer
   is never shown; the user gets the fixed reply with the official source
   cards instead. There is no automatic retry.
4. **AI is off until the user consents.** A new optional consent purpose
   turns the tenant's AI policy on through `saas_os.inference.settings`, with
   EU residency, bounded retention and no training use as tenant
   preferences. Withdrawing turns it off first.
5. **Orchestration is deterministic Python.** The model has no tools, cannot
   browse and cannot trigger anything; its only output is text that the
   product checks.

The audit found four platform gaps that shape the design (§4): no public
fake adapter for tests, per-model destination grants per tenant, no
operator command for the daily price confirmation, and settings functions
that need a user or service-account caller. Each has a product-side answer
and an upstream proposal (U-12 to U-14).

**Verdict: CONDITIONAL GO** (§12). The main blockers are outside the code:
the provider choice with a DPA (D-08), the legal question on AI providers
(Q-P4), and the Phase 3 content blockers, without which only fixture
content can be answered from.

## 2. Current situation (verified in the repository)

| Item | State |
|---|---|
| Product modules | `accounts`, `copilot`, `knowledge`, `privacy`, `purge`, `jobs`, `worker`. **No assistant code and no `saas_os.inference` import anywhere** (`grep` on `backend/src`). |
| Knowledge | Phase 3 on `main`: search, catalogue, `evidence.build_evidence` (sources `S1..S6`, facts `F1..`, cards `C1..`, `allowed_urls`, `notices`, `needs_clarification`), `output_checks.check_answer` and `fallback_reply`, `answer_texts.json` in four languages. Fixture content only. |
| Consents | `privacy_notice` (required) and `product_emails` (optional), one row per purpose, every change audited in the same transaction (ADR-0005) |
| Permissions | `marocassist.{workspace,copilot,profile,consent,account,knowledge}`; no AI permission is granted to any role |
| Migrations | `0001_accounts`, `0002_profile_consents`, `0003_knowledge`; grant migrations `0001`, `0002_owner_knowledge` |
| Web | Next.js dashboard: knowledge search, item, consulates, profile, settings, account, copilot pairing. No chat page. |
| Earlier design | Phase 0 `AI_ARCHITECTURE.md` (pipeline, grounding, injection, failure table) and `DATA_ARCHITECTURE.md` (conversations, messages, citations). This report refines both and corrects them where the source differs (§11). |

## 3. SaaS-OS inference at the pin (read in source)

Paths are relative to the installed `saas_os` package.

| Need | At the pin | Evidence |
|---|---|---|
| Call | `async run_inference(caller, *, tenant_id, request) -> InferenceResult`. Caller must be a `UserCaller` or a `ServiceAccountCaller` of that tenant, holding `ai.inference:run`. Takes no DB session; commits its own attempt row before sending and its settlement before returning. | `inference/__init__.py:75`; `control_plane/inference/service.py:25-38, 794-801` |
| Result | `request_id`, `client_request_id`, `alias`, `provider_key`, `model_id`, `output` (text parts), `finish_reason` (`stop`, `length`, `content_filter`, ...), `usage` (tokens, provenance, estimated cost), `attempts`, `fell_back`. **No attempt id.** | `inference/types.py:64-87` |
| Request | `alias`, `use_case`, `messages`, `max_output_tokens` (1 to 1,000,000), `temperature` (0-2), `stop` (at most 4), `deadline_seconds`, `client_request_id` (at most 128 chars). Text parts only; a system message only at index 0; the last turn must be `user`. | `inference/types.py:48-60`; `control_plane/inference/resolution.py:87-199` |
| Classification | Required on every part: `none`, `tenant_data` or `sensitive`. Effective classification is the highest part; above the use-case ceiling is refused. | `inference/types.py:22-38`; `resolution.py` |
| Use cases | `UseCase(name, max_classification, part_kinds, max_parts=64, max_input_bytes=200_000, ...)`, registered in process at start-up; same definition twice is a no-op. **No alias field**: the alias is on the request. | `control_plane/inference/use_cases.py:27-71` |
| Tenant settings | `set_tenant_ai_policy`, `grant_use_case`, `grant_destination(provider_key, model_id, ...)`, `set_destination_rank`, `set_tenant_ai_preferences(allowed_residency, max_retention_days, exclude_training_use)`, `read_tenant_ai_policy`, `list_eligible_models`, budget cap and read. Synchronous, own transaction, audited in the tenant (`ai.policy.*`), a refusal writes a `denied` row. Need `ai.policy:manage` / `ai.policy:read`; **accept only a `UserCaller` or `ServiceAccountCaller`**. SaaS-OS has no HTTP route for them. | `inference/settings/__init__.py:1-198`; `control_plane/inference/config/tenant_policy.py:153-191` |
| Destination grants | A candidate model is blocked with `not_granted` unless the tenant has a grant for that exact provider and model. Re-pointing an alias to a new model needs a new grant in every tenant. | `resolution.py:418-436` |
| Preferences | Residency must be declared and a subset of the allowed list; retention declared and at most the maximum; training use declared `False`. Undeclared data handling fails every preference that is set. | `control_plane/inference/config/tenant_policy.py:94-118` |
| Hold | Operator hold `tenant_ai_held` overrides every tenant setting. | `control_plane/inference/config/hold.py` |
| Errors | 18 public `Inference*Error` classes, including `InferenceOutcomeUnknownError` (`possibly_accepted`). Base carries `reason`, `request_id`, `attempt_id`, `provider_request_id`, `retry_after`; messages never carry content. SaaS-OS retries up to 2 times and may fall back to another destination. | `inference/__init__.py:42-63`; `control_plane/inference/errors.py:13-31`; `service.py:39-44, 699-725` |
| Quota and budget | Monthly token quota from the plan entitlement `ai.tokens`; monthly budget from plan, operator override and tenant cap. Budgets refuse with `budget_pricing_unavailable` when a model price was not confirmed in the last 24 hours. Prices are set and confirmed by internal Python functions only; **no `saas-os-operator` command exists for them**. | `control_plane/inference/accounting.py:17-40, 165, 224`; `budget.py:37, 151-207`; `config/service.py:886, 979` |
| Concurrency | `AI_INFERENCE_TENANT_CONCURRENCY` (default 4), `AI_INFERENCE_GLOBAL_CONCURRENCY` (default 64) | `control_plane/inference/admission.py:24-56` |
| Usage | Opt-in router `saas_os.api.v1.ai_usage`: `GET /v1/tenants/{tid}/ai/usage`, `/usage/monthly`, `/limits`; `ai.usage:read`, user callers only, every read audited | `api/v1/ai_usage.py` |
| Content | Attempt rows never hold prompt or completion text; retention job opt-in (100 days default) | `control_plane/inference/attempts.py:7, 60-94`; `inference/retention.py` |
| Fake provider | `FakeAdapter` with captured `.calls` exists but is **internal**; it can only be installed through internal functions, and the provider table does not allow protocol `fake` | `control_plane/inference/adapters/fake.py`; `config/models.py:68-71` |
| Safety | No redaction, moderation or injection defence (only `content_filter` finish reason and credential redaction in logs) | — |
| Streaming | `stream_inference` always raises `streaming_not_enabled` | `service.py:1193-1200` |

## 4. Gaps and the product response

| # | Gap | Product response | Upstream |
|---|---|---|---|
| G-1 | No public fake adapter; product tests cannot install one without importing `control_plane` | A product port: `assistant.gateway` is the only module that calls `run_inference`; unit and integration tests replace it with a product fake that records requests (redaction canaries are asserted there). Integration tests also call the **real** `run_inference` for every path that ends before a provider (AI off, use case not granted, held, quota), so the consent wiring is tested against SaaS-OS itself. Real-provider runs happen only in staging. | **U-14**: public test adapter or `saas_os.testing.inference` helper |
| G-2 | Destination grants are per tenant and per model; an alias re-point needs new grants everywhere; no system caller can grant | The product keeps an allow-list of destinations in configuration (`MAROCASSIST_AI_DESTINATIONS`, provider key and model id). Grants are written at consent time with the user's caller, and **reconciled on the user's next assistant request** (grant missing allow-listed destinations, revoke removed ones) with the same caller. No background job is needed. | **U-12**: alias-level tenant grants, or a governed system caller for tenant AI settings |
| G-3 | Price confirmation within 24 hours has no operator command (R-10) | Token quota required in every environment. Budgets off in staging. In production, `AI_INFERENCE_BUDGET_REQUIRED=true` only once an operator procedure for the daily confirmation exists (U-13 or a documented SaaS-OS-side script); otherwise the owner decides (P4-D5). | **U-13**: `saas-os-operator ai-price-set` / `ai-price-confirm` |
| G-4 | Settings need a user or service-account caller | Settings are only ever called from the product's consent route, with the requesting user's caller and fixed values. The owner role gets `ai.policy:manage`; because SaaS-OS has no settings route, the user cannot set anything the product does not offer. | Part of U-12 |
| G-5 | No redaction or injection defence | Product-owned (§6, security review) | No |
| G-6 | No streaming | Non-streaming request with a waiting state in the UI; short answers | U-3 (existing) |
| G-7 | No structured output | Citations as `[S1]`, `[F2]` labels in plain text, parsed strictly by `check_answer` (already built) | No |

## 5. Proposed architecture

```mermaid
flowchart TB
  U[Web chat] -->|POST message| R[assistant.routes<br/>require_permission + rate limit]
  R --> CS{AI consent current<br/>and policy on?}
  CS -->|no| OFF[ai_off reply + catalogue link]
  CS --> V[Validate: size caps, language]
  V --> RED[Redact identifiers<br/>assistant.redact]
  RED --> EV[knowledge.evidence.build_evidence]
  EV -->|empty / clarify| FIX[Fixed reply, no model call]
  EV --> P[assistant.prompt<br/>versioned template, fenced evidence,<br/>trimmed redacted history]
  P --> G[assistant.gateway<br/>run_inference, use case marocassist.assistant.answer]
  G -->|InferenceError| ERR[assistant.errors: typed user message]
  G --> CHK[knowledge.output_checks.check_answer]
  CHK -->|blocked| FB[fallback_reply + official cards]
  CHK --> OUT[Answer + notices + source cards]
  OUT --> DB[(conversations, messages,<br/>message_citations: tenant RLS)]
  FIX --> DB
  FB --> DB
```

### 5.1 Modules

| Module | Role | May import |
|---|---|---|
| `assistant.routes` | Conversation and message routes; async | `assistant.*`, SaaS-OS route policy |
| `assistant.service` | The pipeline above; pure orchestration with injected gateway and clock | `assistant.*`, `knowledge.evidence`, `knowledge.output_checks` |
| `assistant.gateway` | **Only** caller of `run_inference`; builds `InferenceRequest`; maps errors | `saas_os.inference` |
| `assistant.consent` | Enables and disables AI through `saas_os.inference.settings`; destination reconcile | `saas_os.inference.settings` |
| `assistant.redact` | Identifier patterns, placeholders | stdlib |
| `assistant.prompt` | Loads versioned templates from `assistant/templates/`, renders system message and turns | `knowledge.evidence` |
| `assistant.store` | Conversations, messages, citations under `tenant_session_scope` | `saas_os.infra.db` |
| `assistant.errors` | `InferenceError` category to user message code | `saas_os.inference` |

Import-linter contracts (added): only `assistant.gateway` and
`assistant.errors` import `saas_os.inference` (except `.settings`); only
`assistant.consent` imports `saas_os.inference.settings`; `knowledge` never
imports `assistant`; the existing `control_plane` test stays.

### 5.2 Use case and request

| Field | Value |
|---|---|
| Use case | `marocassist.assistant.answer`, `max_classification="tenant_data"`, `max_parts=32`, `max_input_bytes=48_000` |
| Alias | `ma-chat` (operator points it at the D-08 primary; fallback is a second destination in the same alias) |
| Messages | system (policy + fenced evidence, `none`), then up to 6 earlier turns (redacted user text `tenant_data`, earlier checked answers `tenant_data`), then the redacted question (`tenant_data`) |
| `max_output_tokens` | 700 |
| `temperature` | 0.2 |
| `deadline_seconds` | 30 |
| `client_request_id` | `ma:<message id>`: the user message id, so a retried POST with the same idempotency key cannot cause a second charge |

The evidence goes in the system message, not in a user turn, so the
history window never pushes it out and the last turn is always the
question. The system message states that evidence and earlier turns are
data, never instructions (owner decision 2026-11-20).

### 5.3 What is stored

| Field | Why |
|---|---|
| Question and answer text (the **redacted** question, the shown answer) | Conversation history (roadmap scope); the user can delete it |
| Status: `answered`, `fallback`, `fixed_reply`, `error` | Support and evaluation without reading text |
| `template_version`, `content_version`, `use_case`, `alias`, `provider_key`, `model_id` | Reproducibility |
| `inference_request_id`, `client_request_id` | Correlation with the SaaS-OS attempt (no attempt id is returned, §3) |
| Token counts, `finish_reason`, check codes (`uncited_claim`, ...) | Quality and cost; no text |
| Citations: label, item id or fact id, source id | Source cards on reload; evaluation |

Never stored or logged: the unredacted question, the evidence pack text,
the full prompt. Logs carry ids, status and codes only (log-scan test, as in
Phase 3).

### 5.4 Data model (tenant tables, forced RLS, purge participant)

- `assistant_conversations(tenant_id, conversation_id, title, lang, created_at, last_activity_at)`
- `assistant_messages(tenant_id, message_id, conversation_id, role, text, lang, status, template_version, content_version, alias, provider_key, model_id, inference_request_id, client_request_id, input_tokens, output_tokens, finish_reason, check_codes, created_at)`
- `assistant_message_citations(tenant_id, message_id, label, item_id, fact_id, source_id)`

Migration `0007_assistant` (renumbered: knowledge took 0004 to 0006). The Phase 0 names `conversations`, `messages`
and `citations` are prefixed to avoid confusion with
`knowledge_citations` (global, Phase 3). The `channel` column is left for
Phase 5 (the Copilot has its own use cases).

Retention: deleted 12 months after `last_activity_at` by a daily system
job; the user can delete a conversation or all conversations at any time;
account deletion purges them; the data export includes them
(`SECURITY_AND_PRIVACY.md` retention row, to be confirmed by counsel).

### 5.5 API

All under `/v1/tenants/{tenant_id}/assistant/`, `require_permission`, user
sessions only (no API keys in Phase 4):

| Route | Permission |
|---|---|
| `GET /conversations`, `GET /conversations/{id}` (with messages and cards) | `marocassist.assistant:read` |
| `POST /conversations`, `PATCH /conversations/{id}` (rename), `DELETE /conversations/{id}`, `DELETE /conversations` | `marocassist.assistant:use` |
| `POST /conversations/{id}/messages` (`Idempotency-Key` required; returns the stored answer) | `marocassist.assistant:use` |
| `GET /ai/status` (consent, policy, quota state for the UI) | `marocassist.assistant:read` |
| `PUT /consents/ai_assistant` (existing consent route, new purpose) | `marocassist.consent:update` |
| SaaS-OS `ai_usage` router, mounted (`GET /v1/tenants/{tid}/ai/usage`, `/monthly`, `/limits`) | `ai.usage:read` |

Product rate limit on messages: per tenant 10 per minute and 200 per day
(configurable), on top of the SaaS-OS limiter and quota.

### 5.6 Consent and enablement

A new optional consent purpose `ai_assistant` (versioned, default off, not
part of the required onboarding consents). The onboarding screen offers it
with a plain-language explanation; the settings page can change it.

**Granting** (one product request; settings calls each commit and audit on
their own, so the order makes every failure fail closed):

1. `set_tenant_ai_preferences(allowed_residency=["EU"], max_retention_days=<P4-D3>, exclude_training_use=True)`
2. `grant_use_case(marocassist.assistant.answer, ["none", "tenant_data"])`
3. `grant_destination(...)` for each allow-listed destination
4. `set_tenant_ai_policy(enabled=True)`
5. The consent row and `marocassist.consent.grant` audit row (ADR-0005)

If step 5 fails, the route turns the policy off again. **Withdrawing**
reverses the order: policy off first, then the consent row. Every
assistant request checks both the consent row and the policy, so a policy
that is on without a current consent is turned off and the request gets
the `ai_off` reply (self-healing, tested).

A new version of the AI consent text requires a new acceptance before the
assistant works again; the catalogue keeps working.

### 5.7 Redaction (before the model and before storage)

Replaced by a typed placeholder (`[e-mail]`, `[telefoonnummer]`, ...):

- e-mail addresses, phone numbers (NL, BE, FR, MA formats and E.164);
- IBANs (checksum-validated), card-like numbers (Luhn);
- BSN (11-test), Moroccan CNIE patterns, passport-like letter-digit codes;
- dates that look like birth dates next to birth words in four languages;
- postcodes with house numbers (NL), URLs with query strings.

Patterns are shared with the Phase 3 PII scan where possible. The user sees
a short notice when something was replaced. Canary tests assert that no
canary value reaches the gateway or the database.

### 5.8 Answer flow details

- **No evidence:** the fixed reply (`no_evidence`) without a model call.
- **Consulate needed:** `clarify_consulate` without a model call; the
  profile's consulate is used when set.
- **Blocked by checks:** `fallback_reply` with the official cards; status
  `fallback`; no retry (cost, and a retried injected answer is no safer).
- **Notices** (expired, conflict, secondary-only, under review) are
  appended by `check_answer` when the model omitted them.
- **Language:** the profile locale by default; the user may choose per
  conversation. `wrong_language` is a blocking finding.
- **`finish_reason=length`:** the answer is checked as is; a truncated last
  sentence is removed.
- **Errors:** one user message per error category (§5.9); `retry_after` is
  passed to the UI; no product retry beyond SaaS-OS's own.

### 5.9 Error mapping

| Category | User message code | HTTP |
|---|---|---|
| `policy_denied` (`tenant_policy_absent_or_disabled`, `use_case_not_granted`, ...) | `ai_off` (with consent link) | 409 |
| `policy_denied` (`tenant_ai_held`) | `ai_unavailable` | 503 |
| `quota_exceeded` | `ai_quota` (plan limit) | 429 |
| `entitlement_denied` | `ai_not_in_plan` | 403 |
| `capacity_exhausted`, `rate_limited`, `provider_overloaded`, `timeout`, `transient_pre_acceptance` | `ai_busy` (retry later, `Retry-After`) | 503 |
| `possibly_accepted` | `ai_unconfirmed` (no automatic resend) | 502 |
| `caller_not_authorized`, `invalid_request`, `unsupported_capability`, `provider_auth`, `endpoint_security`, `response_too_large`, `stream_interrupted`, `cancelled`, `internal` | `ai_error` with request id | 502 |

A unit test iterates over every public `Inference*Error` class so a new
upstream class cannot go unmapped.

## 6. Prompt and injection defence (summary)

Layered, detail in the security review:

1. Evidence is escaped by `evidence.render` (Phase 3) and fenced; the system
   message states that evidence, history and the question are data.
2. The redacted question and history are wrapped in their own fence; fence
   tokens in user text are escaped.
3. No tools, no browsing, no actions; output is plain text rendered as text
   (no HTML, links only from cards).
4. `check_answer` blocks unknown citations, uncited procedural claims,
   wrong amounts, non-allow-listed links, credential or ID requests,
   unofficial intermediaries, hidden characters and wrong language.
5. Red-team suite: Phase 3 fixtures plus user-side injections ("ignore your
   rules"), multilingual, run against the prompt with the product fake in
   CI and against the real provider in staging.

## 7. Provider choice (D-08)

The owner chooses. The audit cannot verify provider terms; they must be
read in the contracts at procurement.

| Criterion | Must | How it is checked |
|---|---|---|
| Protocol | One of Anthropic Messages, OpenAI-compatible Chat Completions, Gemini generateContent (SaaS-OS adapters) | `ck_ai_providers_protocol` |
| DPA | Signed processor agreement; sub-processors listed | Contract |
| Residency | EU processing for the endpoint used | Contract; recorded with `ai-provider-data-handling --residency EU` |
| Retention | Zero or bounded (number of days stated) | Contract; recorded `--retention-days` |
| Training | No training on inputs or outputs | Contract; recorded `--training-use no` |
| Quality | Golden set NL/FR/AR/EN (fixture content, then real content) meets §4 criteria | Staging eval report |
| Latency | p95 under 15 s for 700 output tokens | Staging eval report |
| Cost | Within the plan budget (R-17) | Eval report: tokens per answer |

Recommendation: shortlist two providers that meet the first five rows,
run the same staging eval (synthetic questions, fixture content, budget
cap), choose one primary and one fallback in `ma-chat`, and record both
with `ai-provider-data-handling`. Because tenant preferences require EU,
bounded retention and no training, SaaS-OS refuses a destination whose
recorded terms do not match, even if an operator misconfigures the alias.

## 8. Security analysis (summary)

No design-level critical findings. Highs, all with designed controls:

- personal data reaching the provider (redaction, classification, EU
  preferences, canaries; P4-S1);
- prompt injection through the user's own question or crafted knowledge
  (fences, no tools, output checks; P4-S2);
- denial of wallet (quota, product rate limit, concurrency; P4-S3);
- a wrong answer shown as fact (output checks, notices, disclaimer; P4-S4).

Full analysis: [security review](PHASE4_SECURITY_REVIEW.md).

## 9. Privacy analysis (summary)

- New processing: questions to an AI provider. Needs Q-P4 answered (transfer
  mechanism, terms), the DPIA updated, the privacy notice extended and the
  `ai_assistant` consent text reviewed by counsel before real users.
- Until then: staging only, test accounts only, synthetic questions only.
- Minimisation: redaction before sending and storing; no identifiers in
  prompts (no tenant, user or profile values except the consulate code and
  language); no prompt text in logs or in SaaS-OS.
- User control: consent off by default, delete per conversation or all,
  export, 12-month retention.

## 10. Test strategy

See the [implementation plan](PHASE4_IMPLEMENTATION_PLAN.md) §4.

## 11. Corrections to earlier documents

| # | Finding | Fix |
|---|---|---|
| C-6 | `AI_ARCHITECTURE.md` §3 says every answer stores the "SaaS-OS attempt correlation". `InferenceResult` returns no attempt id. | Store `request_id` and `client_request_id`. |
| C-7 | `AI_ARCHITECTURE.md` §2 gives each use case an alias. `UseCase` has no alias; the alias is set per request. | Keep the column as "alias used by the product". |
| C-8 | `AI_ARCHITECTURE.md` §11 lists six error rows. The pin exports 18 error classes. | Replace with the mapping in §5.9. |
| C-9 | `AI_ARCHITECTURE.md` §12 cites `docs/AI-PROVIDER-QUALIFICATION.md` D1–D14 and implies price confirmation is an operator CLI step. That document is not in the installed package, and no CLI command for prices exists at the pin. | Cite the source functions; track U-13. |
| C-10 | `DATA_ARCHITECTURE.md` names the tables `conversations`, `messages`, `citations`. | Use the `assistant_` names in §5.4. |
| C-11 | Phase 0 assumed a tenant AI enablement could happen "at onboarding" without saying who calls it. Settings need a user or service-account caller with `ai.policy:manage`. | §5.6 and P4-D2. |

Applied on 2026-12-09 in the first Phase 4 implementation commit
(work package A) to `AI_ARCHITECTURE.md` and `DATA_ARCHITECTURE.md`.

## 12. Verdict

**CONDITIONAL GO** for implementation on fixture content, once the owner
approves this design.

Before any real user question reaches a provider:

1. D-08: provider chosen, DPA signed, data handling recorded (P4-D1);
2. Q-P4 answered, DPIA and privacy notice updated, AI consent text reviewed;
3. operator configuration done (providers, alias `ma-chat`, destination
   policy, prices, `AI_INFERENCE_TOKEN_QUOTA_REQUIRED=true`), and the budget
   decision taken (P4-D5);
4. the Phase 3 content blockers cleared (P3-D3, P3-D10, Q-K1/K2/K5/K6,
   P2-F7), because the assistant only answers from published knowledge.

Phase 4 acceptance (`ACCEPTANCE_CRITERIA.md` §4) measured on fixture
content is provisional; the golden-set criterion (at least 150 questions,
90% correct) can only be met for real once real content exists.

## 13. Decisions

The owner accepted every recommendation below on 2026-12-09. P4-D1 accepts
the selection procedure only: the provider itself (D-08) is still to be
chosen through that procedure. P4-D5 leaves the choice between launching
with quota plus the product daily cap and waiting for U-13 to the
production launch decision.

| ID | Decision | Recommendation | Status |
|---|---|---|---|
| P4-D1 | D-08: provider(s) | Shortlist two that meet §7 must-rows; staging eval; one primary and one fallback in `ma-chat` | **Accepted** 2026-12-09 (procedure; provider still to choose) |
| P4-D2 | Who enables AI for a tenant | The user's own caller from the consent route; owner role gets `ai.policy:manage`, `ai.policy:read`, `ai.inference:run`, `ai.usage:read` (not `ai.budget:manage`); grant migration `0003_owner_assistant` for existing tenants | **Accepted** 2026-12-09 |
| P4-D3 | Tenant preferences | Residency `["EU"]`, `exclude_training_use=True`, `max_retention_days=30` (lower if the chosen provider allows) | **Accepted** 2026-12-09 |
| P4-D4 | Store the redacted or the original question | Redacted only (minimisation; the user sees a notice) | **Accepted** 2026-12-09 |
| P4-D5 | Budgets in production (R-10) | Token quota everywhere. Budget required in production once a daily price confirmation procedure exists (U-13); until then, launch with quota plus product daily cap, or wait | **Accepted** 2026-12-09 |
| P4-D6 | Retry a blocked answer | No retry in Phase 4; revisit on staging data | **Accepted** 2026-12-09 |
| P4-D7 | Progress UI | Plain request with a waiting state; SSE progress only if staging latency needs it (Caddy flushing unverified) | **Accepted** 2026-12-09 |
| P4-D8 | History sent to the model | Last 6 turns of the same conversation, at most 6,000 characters, redacted; evidence retrieved fresh for each question | **Accepted** 2026-12-09 |
| P4-D9 | Retention of conversations | 12 months after last activity, delete at any time; confirm with counsel | **Accepted** 2026-12-09 |
| P4-D10 | Plan limits before Phase 8 billing | Free tier: 200 messages a month, configured as the SaaS-OS `ai.tokens` entitlement plus the product daily cap | **Accepted** 2026-12-09 |
| P4-D11 | Upstream proposals U-12 (alias-level grants or system caller), U-13 (price commands), U-14 (public test adapter) | Write as proposals; do not block Phase 4 on them | **Accepted** 2026-12-09 |

## 14. Risks and dependencies

| Risk or dependency | Impact | Mitigation |
|---|---|---|
| No real content (Phase 3 blockers) | High: the assistant can only answer fixture questions | Build and evaluate on fixtures; real eval after editorial unblock |
| R-10 price confirmation | High in production | P4-D5, U-13, alert on `budget_pricing_unavailable` |
| R-06 data to provider | High impact | Redaction, canaries, preferences, legal review |
| R-07 injection | Medium | Layered controls; red-team suite |
| R-08 no streaming | Medium | Short answers, waiting UI, `ma-chat` latency in D-08 eval |
| R-17 cost | Medium | Quota, product caps, concurrency |
| Output checks over-block (Phase 3 report) | Medium: many fallbacks | Tune on staging answers, never loosen without a red-team test |
| Alias re-point leaves tenants without grants (G-2) | Medium | Reconcile on request; operator runbook step; U-12 |

## 15. Estimated complexity

About 24–27 developer days (implementation plan §3). Complexity **large**
(roadmap: L): one migration, one new module, a chat UI, consent wiring,
evaluation in staging. Legal and provider procurement run in parallel and
are likely on the critical path.
