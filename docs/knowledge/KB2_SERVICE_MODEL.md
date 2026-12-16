# KB-2: service model (implementation record)

Status: implemented on branch `kb-2` on 2026-12-16. Owner decision K-D2,
with its details accepted on 2026-12-16 (see
[OWNER_DECISIONS](OWNER_DECISIONS.md), K-D2). Plan:
[KNOWLEDGE_BASE_IMPLEMENTATION_PLAN](KNOWLEDGE_BASE_IMPLEMENTATION_PLAN.md),
KB-2.

## 1. What the owner decided on 2026-12-16

| Question | Decision |
|---|---|
| Where the closed list of services lives | A content file, `services.json`, reviewed by two people like the terms. Adding a service is a reviewed content change; it needs no code release. |
| Which items need a service key | Every item, exactly one. General explanations (a consulate visit, a consulate page) use `general`. |
| The list | The governance list, with `divorce_civil_status` widened to `civil_status` (extracts, divorce recognition and similar records), plus `kafala`. 13 keys with `general`. |
| Topic-key rule from KB-3 2b | Included: the loader refuses a published item whose topic keys are not all canonical keys in `terms.json`. |
| Migration number | `0005_knowledge_services` (revision `0005_marocassist_services`). The Phase 4 assistant migration becomes `0006`; the Phase 4 documents are updated when WP C starts. |

The 13 keys: `passport`, `cnie`, `consular_registration`, `birth`,
`marriage`, `civil_status`, `nationality`, `legalisation`,
`power_of_attorney`, `attestations`, `death_repatriation`, `kafala`,
`general`. They are content, not code: the real `knowledge/services.json`
is written and reviewed with the first content release. The test fixtures
use the same 13 keys.

## 2. Content format

`services.json`:

```json
{
  "review": {"author": "ed-...", "approver": "ed-...", "approved_at": "2026-11-02"},
  "services": [
    {"service_key": "passport", "names": {"nl": "Paspoort", "fr": "Passeport"}}
  ]
}
```

- `service_key`: `^[a-z0-9_]{2,40}$`, unique.
- `names`: one name per language; Dutch is required (K-D4). Names pass the
  sanitiser and the personal-data scan.
- The list needs an approver who is not the author.

On an item:

- `service_key` (required): one key from `services.json`.
- Per text, optional: `requirements`, a list of
  `{"text": "...", "condition": "..."}` (the condition is optional, for
  example "only for a minor"), and `steps`, a list of sentences in order.
  At most 30 of each, 300 characters per entry, sanitised and scanned like
  the title.
- Every text of an item has the same structure: as many steps, as many
  requirements, and a condition on the same requirements. A translation
  cannot add or drop a document or a step. Position is the link between
  languages; there are no ids per entry.

The loader refuses, with these problem codes:

| Code | When |
|---|---|
| `missing` | an item has no `service_key` |
| `unknown_service` | the key is not in `services.json` (also when the file is absent) |
| `structure_mismatch` | the texts of one item differ in structure |
| `service_name` | a service has no Dutch name |
| `unknown_topic_key` | a published item has a topic key that is not a canonical key of a term |
| `duplicate`, `four_eyes_missing`, ... | as for the other files |

## 3. Database (migration 0005)

Additive, global tables only (no tenant data, no RLS change):

- `knowledge_services (service_key, names jsonb, publication_id)`; the
  names must be an object with a Dutch name. SELECT for the application
  role only.
- `knowledge_items.service_key`, a foreign key to `knowledge_services`.
  It is nullable in the database so that the migration runs on a database
  that already holds content; the loader guarantees it for every item it
  writes, and the next publication fills it.
- `knowledge_item_texts.requirements` and `.steps`: JSON arrays, empty by
  default, at most 30 entries (check constraints).
- `knowledge_items()` also returns the service key, requirements and
  steps.
- `knowledge_search()` and `knowledge_search_fuzzy()` take a last
  parameter `p_service` (NULL: every service). The migration rebuilds them
  from the 0004 builders with one more filter, so the search SQL is not
  copied.
- `knowledge_services(p_service_key)`: services with names and their
  non-withdrawn items (id, kind, status, scopes, published titles), at most
  100 items per service.

The loader writes `knowledge_services` before the items and deletes it
after them, in the same single transaction as before.

## 4. API

Under `/v1/tenants/{tenant_id}/knowledge`, permission
`marocassist.knowledge:read`, like the other reads:

- `GET /services?lang=` lists every service with its name in the requested
  language (else Dutch) and its items with a title in that language (else
  Dutch, else the first). Expired items are listed with status `expired`;
  withdrawn items are not listed.
- `GET /services/{service_key}?lang=`: one service, or 404.
- `GET /items/{item_id}` also returns `service_key`, `requirements` and
  `steps` of the chosen text.
- `POST /search` accepts `service`; the filter applies to every pass of
  the search (strict, relaxed, weak and fuzzy).

`packages/contracts/openapi.json` is regenerated.

## 5. Results

- Search quality is unchanged, as intended: the extended corpus gives
  recall@6 0.96, precision@6 0.79, direct precision@6 0.76, out of scope
  7/7, adversarial scope set 32/33, Darija holdout 0.94 (Arabic 1.00),
  the same as KB-3 2b.
- Topic keys: four synthetic items had keys the term table does not know.
  Search already ignored them, so they were removed (no change in
  behaviour). Renaming two of them to known keys (`life_certificate`,
  `signature_legalisation`) was tried first: direct precision fell from
  0.762 to 0.749, below the 0.75 gate. That is a finding for KB-3, not a
  reason to keep unknown keys: once those items are about a known key, the
  topic-agreement check of M-K5 rejects some of their direct matches.
  Follow-up: look at which questions lose their direct match before real
  content uses these keys.
- Tests: 962 unit and 136 integration tests pass; ruff, mypy and the
  import-linter contracts are green; the content dry run is unchanged (no
  real content yet).

## 6. Limits and follow-ups

- Requirements and steps are not searched. A word that appears only in a
  step and not in the body is not found. Editors keep the body complete;
  indexing the structure is a candidate for a later KB-3 step.
- Requirements and steps are optional, also for procedures. Making steps
  required for `kind: procedure` is a content rule the owner can add once
  real procedures are written.
- No link yet between a requirement and a fact (for example a fee). The
  fact stays the source of the value.
- The services API does not filter by country: all content is for the
  Netherlands.
- The web app does not show services, requirements or steps yet (KB-6).
- KB-4 (consulate services) and KB-5 (translation governance, source text)
  build on this model. KB-5 decides which text is the source text; until
  then every text of an item must have the same structure.
