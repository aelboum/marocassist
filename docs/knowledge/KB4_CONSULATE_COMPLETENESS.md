# KB-4 Consulate completeness

Status: implemented on branch `kb-4`, 2026-12-17. Plan:
[KNOWLEDGE_BASE_IMPLEMENTATION_PLAN](KNOWLEDGE_BASE_IMPLEMENTATION_PLAN.md)
section KB-4. Research behind the values:
[CONSULAR_SERVICES_CATALOG](CONSULAR_SERVICES_CATALOG.md).

## 1. Owner choices (2026-12-17)

| Question | Choice |
|---|---|
| Database change | Migration `0006_consulate_completeness` (revision `0006_marocassist_consulates`). The Phase 4 assistant migration becomes `0007`; the Phase 4 documents are updated when WP C starts. |
| Single source | Optional `also_source_ids` on each attribute: further registered sources that confirm the same value. None given means the API labels the value `single_source: true`. |
| Known conflict | Optional `conflict` note (at most 200 characters). The loader and the database refuse status `verified` while a conflict is noted; the API returns the note with status `conflict`. |
| E-mail (K-D7) | The API removes `email` from a contact value unless the attribute is verified, so no client can show it by mistake. The web page says "not yet verified, see the official source". |

## 2. Content format

A new attribute kind in `consulates.json`:

```json
{
  "attribute": "services",
  "value": ["passport", "cnie", "consular_registration"],
  "source_id": "src-...",
  "also_source_ids": ["src-..."],
  "verified_at": "2026-11-01",
  "review_due_at": "2027-04-30",
  "status": "pending_review",
  "review": {"author": "...", "approver": "...", "approved_at": "..."}
}
```

- `value`: a non-empty list of keys from `services.json`, each once;
  `general` is not a service a consulate offers.
- Like every attribute it has its own source, date, status and four-eyes
  review; review within 180 days.
- `also_source_ids` (any attribute, at most 5): each must be registered,
  allow `cite_fact`, be verified (unless the attribute is withdrawn), and
  differ from `source_id`.
- `conflict` (any attribute): a short note on what disagrees, for example
  "A second source gives house number 52 (K-C2)".
- Jurisdictions stay empty until an official source exists (unchanged).

## 3. Problem codes

| Code | When |
|---|---|
| `value` | `services` is not a non-empty list |
| `unknown_service` | a key is not in `services.json`, or is `general` |
| `duplicate` | a service listed twice; an extra source repeated or equal to `source_id` |
| `unknown_source`, `rights_not_permitted`, `source_not_verified` | now also checked for each extra source |
| `conflict_verified` | an attribute with a conflict note has status `verified` |

## 4. Database (migration 0006)

- `consulate_attributes.attribute` also accepts `services`.
- `consulate_attributes.also_source_ids text[]` (default empty; at most 5;
  never contains `source_id`). Not a foreign key, because arrays cannot be;
  the loader checks every id.
- `consulate_attributes.conflict text` with the check
  `conflict IS NULL OR (status <> 'verified' AND length(conflict) <= 200)`.
- `knowledge_consulates()` also returns `conflict` and `also_sources` (the
  source cards of the extra sources). It is the 0003 function with those
  fields added, built from the 0003 builder; the signature and grants are
  unchanged.
- Downgrade restores the 0003 function, deletes `services` attributes
  (published content, reloaded by the loader) and drops the new columns.

## 5. API

`GET /consulates` and `GET /consulates/{code}`, per attribute:

| Field | Meaning |
|---|---|
| `status` | `verified`, `pending_review`, `expired`, or `conflict` (new; wins over the others) |
| `single_source` | true when no further source confirms the value |
| `conflict` | the editor's note, or null |
| `source` | source card, label 1 |
| `also_sources` | source cards of the extra sources, labels 2 and up |
| `value` | for `contact`, without `email` unless `status` is `verified` |

`services` is listed in `missing` when a consulate has no such attribute.
The web consulate page shows service names (from `GET /services`), the
"1 source" label, "also confirmed by" with links, the conflict notice with
the note, and the e-mail notice for an unverified contact.

## 6. Fixtures

`backend/tests/fixtures/knowledge/valid/consulates.json` now holds all four
consulates (Amsterdam, 's-Hertogenbosch, Rotterdam, Utrecht). Values are
fixtures, not real content: street names, phone numbers and e-mail
addresses are invented. They cover a verified `services` attribute with a
second source, an unverified contact with an e-mail, a verified contact with
an e-mail, and an address with a conflict note.

## 7. Results

- Backend: 972 unit and 137 integration tests pass (including the migration
  round trip); ruff, mypy and the import rules are clean.
- Web: types, lint, 33 tests and the production build pass.
- Search evaluation sets are unchanged (they do not use `valid/`).

## 8. Limits

- No real consulate services are known yet: the research found no official
  list for any consulate (catalogue section 1). Real `services` attributes
  wait for owner action O-1 (read the Moroccan sources).
- Search does not use the services attribute; a question about a service at
  a given consulate still relies on the items' consulate scope.
- The conflict note is editor text in one language; it is shown as-is.
