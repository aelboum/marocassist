# Runbook: AI assistant operations

For the platform operator. Design: [ADR-0008](../adr/0008-assistant-orchestration.md),
[Phase 4 architecture report](../phase-4/PHASE4_ARCHITECTURE_REPORT.md) §3, §5 and §7,
[AI architecture](../architecture/AI_ARCHITECTURE.md) §12.

> **No real provider yet.** Until all of these are in place, AI stays off
> everywhere except a staging tenant with test accounts and synthetic
> questions:
>
> - the provider is chosen (D-08, procedure P4-D1) and its processing
>   agreement is signed;
> - counsel has answered Q-P4 and reviewed the consent and notice text
>   ([draft](../phase-4/AI_PRIVACY_NOTICE_DRAFT.md));
> - the DPIA is updated;
> - for production only: the budget decision P4-D5 is taken (§6).

## 1. Who does what

| Layer | Owns | Never |
|---|---|---|
| Operator (`saas-os-operator ai-*`) | Providers, credentials by secret name, data-handling facts, models, the alias `ma-chat`, the destination policy per classification, holds, quotas, prices | Turns AI on for a tenant (that is the user's own consent) |
| MarocAssist configuration | `MAROCASSIST_AI_ALIAS`, `MAROCASSIST_AI_DESTINATIONS`, product rate limits | Holds provider credentials or calls a provider |
| The user (consent route) | Turns AI on or off for their own tenant, with fixed values | Chooses providers, residency, retention or budgets |

Every `ai-*` command is one audited SaaS-OS configuration call with
`--operator <user id>` (permission `platform.ai_provider:manage`,
`platform.ai_policy:manage`, `platform.ai_tenant_hold:manage` or
`platform.ai_config:read`). Every write except `ai-show` and `ai-hold-show`
needs `PLATFORM_CONFIG_DATABASE_URL` in the command's environment, and most
need `--reason` (a ticket reference, no personal data). There is no HTTP
route for any of this.

## 2. Set up a provider (once per provider)

Do this for the primary and the fallback provider. The examples use the
placeholder key `prov-a`; use the real provider key.

1. **Secret.** Provision the API key as a deployment secret, list its name
   in `AI_PROVIDER_CREDENTIALS`, and never put the value on a command line.
2. **Provider:**

   ```sh
   saas-os-operator ai-provider-create --key prov-a \
       --protocol anthropic_messages|openai_chat_completions|gemini_generate_content \
       --base-url https://<provider endpoint, EU> --credential-ref PROV_A_API_KEY \
       --operator <user id> --reason "<ticket>: add provider"
   saas-os-operator ai-provider-confirm-binding --key prov-a --operator <user id> --reason "<ticket>"
   ```

   Changing the endpoint origin (`ai-provider-endpoint`) or the secret
   name (`ai-provider-credential`) clears the binding. Run
   `ai-provider-confirm-binding` again afterwards.
3. **Data handling.** Record what the contract says, and nothing more
   generous:

   ```sh
   saas-os-operator ai-provider-data-handling --key prov-a \
       --residency eu --retention-days <N, at most 30> --training-use no \
       --operator <user id> --reason "<ticket>: DPA terms"
   ```

   Tenants require residency `eu`, retention at most 30 days and no
   training (P4-D3). SaaS-OS refuses a provider whose recorded facts do not
   match, so a missing or wrong record makes AI unavailable, never unsafe.
4. **Model:**

   ```sh
   saas-os-operator ai-model-create --provider prov-a --model <model id> \
       --capability text_input --capability text_output --max-output-tokens <limit> \
       --operator <user id> --reason "<ticket>"
   ```

5. **Destination policy.** Allow `none` and `tenant_data`; never
   `sensitive`. Each command also takes `--operator` and `--reason`:

   ```sh
   saas-os-operator ai-destination-policy --provider prov-a --classification none --allowed yes ...
   saas-os-operator ai-destination-policy --provider prov-a --classification tenant_data --allowed yes ...
   saas-os-operator ai-destination-policy --provider prov-a --classification sensitive --allowed no ...
   ```

6. **Private endpoints only:** `ai-trust-create --host ... --port 443
   --network <CIDR> --expires-at ...`. Public provider endpoints need no
   trust entry.
7. Check the result with `saas-os-operator ai-show --operator <user id>`.

## 3. The alias and the MarocAssist allow-list

The product sends every request to one alias (default `ma-chat`), and
tenants only reach destinations they were granted.

1. Point the alias at the primary, then the fallback:

   ```sh
   saas-os-operator ai-alias-set --alias ma-chat \
       --candidate prov-a:<model id> --candidate prov-b:<model id> \
       --operator <user id> --reason "<ticket>"
   ```

2. Set the **same** destinations in the MarocAssist environment (app and
   worker), as `provider_key/model_id` separated by commas, at most 8:

   ```sh
   MAROCASSIST_AI_ALIAS=ma-chat
   MAROCASSIST_AI_DESTINATIONS=prov-a/<model id>,prov-b/<model id>
   ```

   An invalid value stops the app at start-up, with a message that names the
   variable but not its value. Empty means AI cannot be turned on for anyone.
3. Restart the app and the worker.

**Re-pointing the alias to a new model** (security review P4-S6): add the
new destination to `MAROCASSIST_AI_DESTINATIONS` in the same change, and
restart. Each tenant gets the new grant on its next question, and loses
removed ones (`assistant.consent.reconcile_destinations`, called with the
user's own caller). If the alias names only models that are not in the
allow-list, every tenant's questions are refused until the allow-list
matches.

## 4. Limits: quota, concurrency and product caps

| Limit | Where | Value |
|---|---|---|
| Monthly token quota | SaaS-OS plan entitlement `ai.tokens`; `AI_INFERENCE_TOKEN_QUOTA_REQUIRED=true` in **every** environment | Free tier: about 200 messages a month (P4-D10). Size it from the staging eval's tokens per answer |
| Concurrency | `AI_INFERENCE_TENANT_CONCURRENCY` (default 4), `AI_INFERENCE_GLOBAL_CONCURRENCY` (default 64) | Keep the defaults until staging data says otherwise |
| Product rate limit per tenant | `MAROCASSIST_ASSISTANT_PER_MINUTE` (1–1000, default 10), `MAROCASSIST_ASSISTANT_PER_DAY` (1–100000, default 200) | Defaults |
| Per request | Fixed in code: question 2,000 characters, 700 output tokens, 30 s deadline, 6 history turns | — |

The product does **not** check that a token quota exists (code security
review P4-R7). Without one, spend is bounded only by the product caps.
Check `AI_INFERENCE_TOKEN_QUOTA_REQUIRED=true` at every deploy. A rate-limit
backend failure answers 503: the limiter fails closed. A repeated request
with the same idempotency key also counts against the product limit.

## 5. Holds

Stop AI for one tenant at once, for example after abuse, a security
incident or a contract problem:

```sh
saas-os-operator ai-hold-set --tenant <tenant id> --hold-reason security|contractual|spending|operator --operator <user id>
saas-os-operator ai-hold-show --tenant <tenant id> --operator <user id>
saas-os-operator ai-hold-lift --tenant <tenant id> --operator <user id>
```

A held tenant sees `ai_unavailable` ("not available right now"), not the
consent prompt: the hold is not the user's to fix. The tenant's consent and
policy are left as they are, so lifting the hold restores the assistant.

To stop a **provider** for everyone, disable it
(`ai-provider-status --key prov-a --status disabled`). The alias then falls
back to the next candidate. To stop AI for everyone, also empty
`MAROCASSIST_AI_DESTINATIONS` and restart: no tenant can then be granted a
destination.

## 6. Prices and budgets (open: R-10, U-13, P4-D5)

SaaS-OS budgets refuse requests (`budget_pricing_unavailable`) when a model
price was not confirmed in the last 24 hours. At the pin, prices can only
be set and confirmed through internal Python functions. No
`saas-os-operator` command exists, and this runbook offers no procedure.

- **Staging:** `AI_INFERENCE_BUDGET_REQUIRED=false`; quota only.
- **Production:** the owner decides (P4-D5): either launch with quota plus
  the product daily cap, or wait for an operator command (upstream U-13).
  Do not turn budgets on without a daily confirmation procedure: every
  request would fail the next day.

## 7. Monitoring and alerts

Product logs carry ids, status and codes only, never question or answer
text. SaaS-OS attempt rows hold no prompt or completion text. Turn on the
SaaS-OS attempt retention job (opt-in, 100 days by default) and record the
value in the privacy notice.

| Signal | Source | Act when |
|---|---|---|
| `assistant_answer` with `status=fallback` | Product log (`check_codes`) | The fallback rate is above the staging baseline for a day. Read the check codes, never the text; loosen a check only together with a red-team test |
| `assistant_answer` with `status=error` and check code `ai_busy` | Product log | Sustained: check provider status and concurrency |
| `assistant_gateway_failed` | Product log (exception class only) | Any: a product bug; open an issue |
| Refusal reason `no_eligible_destination` or `not_granted` | SaaS-OS inference | After an alias change: the allow-list does not match (§3) |
| `budget_pricing_unavailable` | SaaS-OS inference | Any, if budgets are on (§6) |
| Tenants at the quota | SaaS-OS usage (`/ai/usage`, `/ai/limits`) | Many tenants at the cap: review the plan quota |
| `possibly_accepted` (`ai_unconfirmed` for the user) | SaaS-OS inference | Repeated: the provider times out after accepting; check the deadline |
| `marocassist_assistant_retention` | Worker log | Missing for more than two days |

## 8. Staging evaluation run

Before choosing a provider, and before every change of model:

1. Publish the eval fixture content into staging
   (`marocassist.knowledge.loader`).
2. Create a test user and tenant, and turn the assistant on as that user.
3. Give the tenant a small token quota: that is the hard cost cap.
4. Run with `ENVIRONMENT=staging`. The script refuses every other value
   except `development`:

   ```sh
   python -m marocassist.assistant.eval_run backend/tests/fixtures/assistant/answers.json \
       --tenant-id <tenant> --user-id <user> --max-tokens 20000 \
       --report docs/phase-4/eval/<date>-<provider>.md
   ```

5. Fill in [the report template](../phase-4/ANSWER_EVAL_REPORT_TEMPLATE.md)
   and commit the report. The script deletes its test conversations.

The recorded answers in `answers.json` are used only in CI. The staging
run asks the real model the same questions.

## 9. Incident: personal data reached a provider

1. Put a hold on the tenant (§5), reason `security`.
2. Find the message by id in `marocassist.assistant_messages` (the stored
   question is the redacted one), and the SaaS-OS attempt by
   `inference_request_id`. Do not copy the text into a ticket.
3. Ask the provider to delete the request under the processing agreement.
4. Add the missed pattern to `backend/tests/fixtures/assistant/redaction_corpus.json`
   as a canary, then fix `assistant/redact.py`.
5. Follow the data-breach procedure (notification within 72 hours where it
   applies).
