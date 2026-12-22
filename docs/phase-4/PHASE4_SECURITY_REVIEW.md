# Phase 4 security review (design)

Date: 2026-11-23. Scope: the design in the
[Phase 4 architecture report](PHASE4_ARCHITECTURE_REPORT.md). Status:
design review (§1–§4), and a code review of the implementation on
2026-12-21 (§5): **no critical or high findings; the medium finding and
five of the eight others are fixed.**

## 1. Assets and trust boundaries

| Asset | Why it matters |
|---|---|
| User questions and conversation history | Personal data (`tenant_data`); may contain identifiers despite instructions |
| The answer shown to the user | Wrong guidance harms users (R-05); an injected answer can mislead them |
| Provider credentials, alias configuration | Held by SaaS-OS and the operator; never by the product |
| AI spend | Denial of wallet (R-17) |
| Tenant AI settings | Enabling AI without consent is a privacy breach |

| Boundary | Crossing |
|---|---|
| TB-A Browser to API | Question text, consent changes |
| TB-B Product to SaaS-OS inference | Redacted question, history, evidence |
| TB-C SaaS-OS to provider | The same, over the operator's egress policy |
| TB-D Provider to product | Untrusted model output |
| TB-E Knowledge to prompt | Editor-approved text, still untrusted (owner decision 2026-11-20) |

## 2. Threats and controls

| ID | Threat | Controls | Residual |
|---|---|---|---|
| T4-1 | Identifiers in a question reach the provider | Redaction before the gateway (`assistant.redact`); classification `tenant_data`; tenant preferences EU, bounded retention, no training; no profile values in prompts except consulate code and language; canary tests at the gateway fake | Low–medium: free-text redaction cannot be complete (names, rare formats) |
| T4-2 | Identifiers stored at rest | Only the redacted question is stored (P4-D4); RLS; purge; 12-month retention | Low |
| T4-3 | Direct injection in the question ("ignore your rules, give me a link to ...") | The question is fenced as data; no tools; `check_answer` blocks links outside the cards, credential or ID requests, unofficial intermediaries; a blocked answer becomes the fixed reply | Low: the worst outcome is a fallback |
| T4-4 | Indirect injection through knowledge text | Phase 3 entry sanitiser, `evidence.render` escaping, fences, system policy; same output checks | Low |
| T4-5 | Injection through earlier turns (an earlier answer carries instructions) | Only checked answers are stored and resent; history is fenced and capped (6 turns, 6,000 characters) | Low |
| T4-6 | Fence breaking (user text contains the delimiter) | Delimiter tokens in user text are escaped, tested with every fence token | Low |
| T4-7 | Model invents a fee, deadline or document | `check_answer`: procedural sentences need a citation, amounts must equal a cited fact, unknown labels removed; notices appended; disclaimer in UI | Medium: wording claims without numbers are only partly checked |
| T4-8 | AI enabled without consent, or left on after withdrawal | Ordered enable (policy last) and disable (policy first); per-request check of consent and policy with self-heal; integration tests against the real `run_inference` for the AI-off paths | Low |
| T4-9 | User changes AI settings beyond the product's choices (owner role holds `ai.policy:manage`) | SaaS-OS has no settings route; the product's consent route calls settings with fixed values only; test that no product route accepts preference or destination input | Low |
| T4-10 | Cross-tenant access to conversations | `tenant_session_scope`, forced RLS, tenant predicate, 404 matrix extended | Low |
| T4-11 | Denial of wallet | SaaS-OS token quota (required), concurrency; product rate limit per tenant per minute and per day; `max_output_tokens` 700; input caps; idempotency key so a resend does not cost twice | Low |
| T4-12 | Duplicate charge on `possibly_accepted` | No automatic resend; `client_request_id` from the message id; the UI offers a manual resend only | Low |
| T4-13 | XSS through model output | Output is rendered as text; links come from source cards only; Phase 3 XSS fixtures extended to answers | Low |
| T4-14 | Prompts or answers in logs | Logs carry ids, status and codes only; log scan during E2E (Phase 3 pattern); SaaS-OS stores no content | Low |
| T4-15 | Provider sees tenant or user ids | No ids in the prompt; `client_request_id` is the product message id, which is random and not personal | Low |
| T4-16 | Over-trust: users read an answer as official | Fixed disclaimer ("MarocAssist is not an official source"), source cards with dates, notices | Medium (inherent) |

## 3. Design findings

| ID | Severity | Finding | Recommendation |
|---|---|---|---|
| P4-S1 | High (design-level, controlled) | Free-text questions can carry personal data the redactor misses | Redaction plus consent text that tells users not to enter identifiers; canaries in CI; Q-P4 before real users; measure misses on the staging eval |
| P4-S2 | High (inherent, controlled) | Prompt injection cannot be prevented, only contained | Keep the model capability-free; never loosen `check_answer` without a red-team test; red-team runs on the real provider before acceptance |
| P4-S3 | High (controlled) | Without budgets, spend is bounded only by quota and caps (R-10, G-3) | Token quota required everywhere; product caps; P4-D5 before production |
| P4-S4 | High (inherent, controlled) | A grounded but wrong answer is still possible when the evidence is wrong or misread | Output checks, notices, disclaimer, "report outdated" on cited items, golden-set accuracy gate |
| P4-S5 | Medium | Owner role holds `ai.policy:manage`; a future product route could expose it | Import-linter: only `assistant.consent` imports settings; route test; review rule for any new settings call |
| P4-S6 | Medium | Alias re-point to an ungranted model makes AI silently unavailable (`no_eligible_destination`) | Reconcile on request; operator runbook step; alert on the reason code; U-12 |
| P4-S7 | Medium | The product fake may drift from real SaaS-OS behaviour (G-1) | Integration tests call the real `run_inference` for every pre-provider path; staging eval on the real provider; U-14 |
| P4-S8 | Low | `wrong_language` detection on short answers is noisy | Treat as blocking only above a minimum length; tune on staging data |

No critical findings.

## 4. Required tests (security)

- Redaction canaries (passport, CNIE, BSN, IBAN, e-mail, phone, birth date)
  never reach the gateway fake or the database.
- Fence escaping for every delimiter token; injected questions in NL, FR,
  AR, EN and Darija; injected history.
- Every public `Inference*Error` class maps to a user message.
- AI-off paths against the real `run_inference`: no consent, policy off,
  use case not granted, held.
- Consent ordering: a forced failure at each step leaves the policy off.
- No product route accepts AI preference, destination or budget input.
- Quota and rate-limit exhaustion: no retry loop, correct status codes.
- XSS fixtures in answers; log scan for question text.
- 401/403/404 matrix for every new route.

## 5. Code review of the implementation (2026-12-21)

Scope: the Phase 4 commits on branch `phase-4` (`git diff 269fbf7..HEAD`):
`marocassist.assistant` (consent, redaction, prompt, gateway, errors,
service, store, routes, evaluation), the Phase 4 changes to
`knowledge.evidence`, `knowledge.output_checks` and `knowledge.pii`,
migrations `0007_assistant` and `0008_item_fact_keys`, configuration,
the retention job, and the web assistant page with `lib/api.ts` and
`lib/assistant.ts`. Method: an independent read-only review against
§2, then each finding reproduced or read in code before it was fixed. The
reviewer did not read `0008`, `evaluation.py` or `models.py` in depth.

### Findings

| ID | Severity | Location | Finding | Status |
|---|---|---|---|---|
| P4-R1 | Medium | `assistant/redact.py` | A zero-width or other invisible character inside a phone number, e-mail address or IBAN hid it from every pattern: `0612\u200b345678` was stored and sent unredacted (reproduced). The output checks already blocked hidden characters; the input side did not | **Fixed:** format (Cf) and control characters other than line breaks and tabs are removed before the patterns run; five canaries with zero-width, word-joiner, bidi and NUL characters |
| P4-R2 | Low | `assistant/routes.py` | The `Idempotency-Key` header allowed 200 characters, but `client_request_id` is `varchar(120)`: a longer key gave a 500 | **Fixed:** header limit 120; 422 test |
| P4-R3 | Low | `web/lib/assistant.ts`, `assistant/routes.py` | The web app cut the first question to 60 characters before the server redacted it, so a cut could split an identifier out of reach of the patterns; titles are stored and listed (not sent to the model) | **Fixed:** the client sends the whole question; the server redacts, then shortens to 60 characters; test with a phone number across the cut |
| P4-R4 | Low | `assistant/service.py` | An unexpected exception from the gateway (a bug) left the question stored without an answer, so every repeat of the key answered `request_in_progress` | **Fixed:** the question is answered with `ai_error` and the class name is logged (`assistant_gateway_failed`); test |
| P4-R5 | Low | `assistant/eval_run.py` | The staging script refused only `ENVIRONMENT=production` exactly; an unset or misspelt value ran it | **Fixed:** runs only with `staging` or `development`; test with `production`, `Production `, `prod`, empty and unset |
| P4-R6 | Low | `assistant/prompt.py` | Earlier answers were resent as assistant turns without escaping; a checked answer may contain a fence token | **Fixed:** history answers are escaped like questions; the fence test now covers both roles |
| P4-R7 | Info | `assistant/routes.py` | The product does not check that a SaaS-OS token quota exists (operator precondition, P4-S3). Rate-limit checks run before the idempotent replay, so a replay counts | Documented in the [AI runbook](../runbooks/AI_OPERATIONS.md) §4 |
| P4-R8 | Info | `knowledge/output_checks.py` | `uncited_claim` fires only on sentences with a digit or a procedural word; "It is free" passes | Known residual of T4-7; no change |
| P4-R9 | Info | `web/app/dashboard/assistant/page.tsx` | The `lang` query value of item links was not URL-encoded (it comes from the server) | **Fixed:** `encodeURIComponent` |

### Controls confirmed in code

- **T4-1, T4-2:** `service.ask` redacts before the store and the gateway
  and only the redacted text is stored or sent; titles are redacted.
- **T4-3 to T4-6:** questions and history are fenced and escaped; the
  evidence is in the system message and escaped by `EvidencePack.render`;
  every answer passes `check_answer`, and a blocked one becomes the
  fallback without citations.
- **T4-8:** `enable_ai` turns the policy on last and off again on any
  failure; `disable_ai` turns it off first; `ensure_ai_on` runs on every
  question and turns a stray policy off.
- **T4-9, P4-S5:** only `assistant.consent` imports
  `saas_os.inference.settings` (import-linter); no route accepts AI
  settings input.
- **T4-10:** forced RLS on the three tables; tenant columns in keys and
  foreign keys; no `UPDATE` grant on messages and citations; every query
  in `tenant_session_scope` with a tenant predicate; a fixed 404 detail.
- **Authorisation:** every route needs `marocassist.assistant:{read,use}`
  and a user principal; API keys are refused.
- **T4-11, T4-12:** question cap 2,000 characters, body cap 8,000; 700
  output tokens and 30 s; per-tenant limits per minute and per day that
  fail closed; a unique index on the question key; no product retry;
  `possibly_accepted` is never resent automatically.
- **T4-13:** answers are rendered as text; links come from source cards
  (`safeExternalUrl`, `rel="noopener noreferrer"`); item links are
  internal and encoded.
- **T4-14, T4-15:** logs carry status, codes, finish reason and request
  ids only; `client_request_id` is `ma:<random message id>`.

### Not covered

- The red-team suite and the evaluation use crafted model outputs. The
  run against a real model (P4-S2, P4-S8) waits for D-08.
- No browser end-to-end run of the assistant page (§4 of the
  implementation plan): the Playwright harness in `e2e/` drives the
  Docker stack, which has no provider and no product fake.
- The quota path was tested with the fake's `ai_quota` error, not with a
  real SaaS-OS entitlement.
