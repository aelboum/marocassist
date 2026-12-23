# ADR-0008: Assistant orchestration on governed inference

Status: **Accepted** (2026-12-21). Proposed 2026-11-23; the owner accepted
the decisions P4-D1 to P4-D11 on 2026-12-09. **Implemented** on branch
`phase-4` (2026-12-17 to 2026-12-21, not yet merged); see
[Implementation](#implementation-phase-4) below and the
[Phase 4 report](../phase-4/PHASE4_REPORT.md). The provider (D-08) is
not chosen yet: nothing has been sent to a real model.
Context: [Phase 4 architecture report](../phase-4/PHASE4_ARCHITECTURE_REPORT.md).

## Decision

- Every model call goes through `saas_os.inference.run_inference`, from one
  product module, `marocassist.assistant.gateway`. No provider SDK, no
  `saas_os.control_plane` import, no direct provider connection. Enforced
  by import-linter and the existing `control_plane` test.
- One use case, `marocassist.assistant.answer`, ceiling `tenant_data`,
  alias `ma-chat`. Evidence parts are `none`; the question and history are
  `tenant_data`; `sensitive` is never granted.
- Orchestration is deterministic Python: validate, redact, build the
  Phase 3 evidence pack, render a versioned prompt, call the gateway, run
  `knowledge.output_checks.check_answer`. The model has no tools and its
  output is only ever text the product checks.
- No evidence, or a missing consulate, gives a fixed reply without a model
  call. A blocked answer gives `fallback_reply` with the official cards.
  There is no product retry.
- AI is enabled per tenant by the user's own consent (`ai_assistant`),
  through `saas_os.inference.settings` with the user's caller and fixed
  values: preferences first, then the use-case and destination grants,
  then the policy; withdrawal turns the policy off first. Each request
  checks consent and policy and turns a stray policy off.
- Only the redacted question and the shown answer are stored, in tenant
  tables under forced RLS, with ids, versions, token counts and check codes.
  No prompt or evidence text is stored or logged.
- Tests use a product fake behind `assistant.gateway`, plus the real
  `run_inference` for every path that ends before a provider. Real-provider
  runs happen only in staging.

## Rejected

- Calling a provider directly, or through a product adapter: bypasses
  classification, destination policy, quotas, budgets and the attempt
  ledger.
- Letting the model pick tools or actions: no capability to abuse is the
  strongest injection control.
- A product-side copy of AI settings: SaaS-OS already stores and audits
  them.
- Importing SaaS-OS's internal `FakeAdapter` in tests: crosses the
  `control_plane` boundary; proposed upstream instead (U-14).
- A background job that grants destinations: settings need a user or
  service-account caller; reconcile on the user's own request instead
  (upstream U-12).
- Retrying a blocked answer: doubles cost and a second injected answer is
  no safer.

## Consequences

- The owner role holds `ai.policy:manage`. This is safe only while no
  product route passes user input to the settings functions; a contract and
  a route test keep it that way.
- An operator re-pointing `ma-chat` to a new model must add it to
  `MAROCASSIST_AI_DESTINATIONS`; tenants receive the grant on their next
  request.
- Budgets in production depend on a daily price confirmation that has no
  operator command at the pin (R-10, U-13, P4-D5).
- The answer quality bar can only be measured for real after real
  content is published.

## Implementation (Phase 4)

- **Modules** in `marocassist.assistant`: `consent` (enable, disable,
  reconcile, per-request check), `redact`, `prompt` (template
  `templates/answer_v1.txt`), `gateway` (the only `run_inference` call),
  `errors` (all 18 public error classes mapped to 7 user codes), `service`
  (the pipeline), `store`, `routes`, `evaluation` and `eval_run`.
  Import-linter: only `gateway` and `errors` import `saas_os.inference`,
  only `consent` imports its settings, and `knowledge` and `copilot` never
  import `assistant`.
- **Data:** migration `0007_assistant` (`assistant_conversations`,
  `assistant_messages`, `assistant_citations`; forced RLS; purge
  participant, export section, 12-month retention job
  `marocassist_assistant_retention`). Migration `0008_item_fact_keys`
  links knowledge items to their facts so fees reach the evidence pack
  (owner decision 2026-12-18).
- **Permissions:** `marocassist.assistant:{read,use}`, plus the AI
  permissions for the owner role (P4-D2), granted to existing tenants by
  `0003_owner_assistant`.
- **Routes** under `/v1/tenants/{tenant_id}`: `GET /ai/status`;
  conversations (list, create, read, rename, delete, delete all); `POST
  /conversations/{id}/messages` with a required `Idempotency-Key`; the
  SaaS-OS `ai_usage` router. The AI consent goes through the existing
  `PUT /consents/ai_assistant`.
- **Web:** `/dashboard/assistant` in NL, FR, AR and EN, with RTL; the AI
  switch in onboarding and settings.
- **Operator steps:** [AI runbook](../runbooks/AI_OPERATIONS.md).

### Deviations from the decision

- SaaS-OS residency tags are lower case: the tenant preference is `eu`,
  not `EU`.
- The product rate limit applies to repeated requests with the same
  idempotency key too (code security review P4-R7).
- Invisible characters are removed from questions before redaction
  (P4-R1). The stored question is therefore not byte-identical to what
  the user typed, even where nothing was redacted.
