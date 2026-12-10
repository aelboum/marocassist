# Knowledge base audit

Status: 2026-12-09. Audit and design only. No code, database, migration,
commit or pull request was changed for this document. Audited code: `main` at
`41ea169` (the local `phase-4` branch does not touch the knowledge module).

This folder adds to, and does not replace, `docs/product/CONSULATES.md`,
`docs/research/OFFICIAL_DATA_SOURCES.md` and the Phase 3 documents.

Related documents in this folder:
[CONSULAR_SERVICES_CATALOG](CONSULAR_SERVICES_CATALOG.md),
[SOURCE_REGISTER](SOURCE_REGISTER.md),
[CONTENT_GOVERNANCE](CONTENT_GOVERNANCE.md),
[MULTILINGUAL_STRATEGY](MULTILINGUAL_STRATEGY.md),
[SEARCH_EVALUATION_PLAN](SEARCH_EVALUATION_PLAN.md),
[KNOWLEDGE_BASE_IMPLEMENTATION_PLAN](KNOWLEDGE_BASE_IMPLEMENTATION_PLAN.md),
[KNOWLEDGE_BASE_SECURITY_REVIEW](KNOWLEDGE_BASE_SECURITY_REVIEW.md).

## 1. Headline facts

1. **The knowledge base holds no real content.** `knowledge/` contains only
   `README.md` and `content.schema.json`. There is no `manifest.json`, item,
   fact, source, term or consulate file. `knowledge/README.md` states that no
   real content may be added yet. A production database loaded from this
   folder would have zero searchable records.
2. **Everything searchable today is test fixtures** in
   `backend/tests/fixtures/knowledge/`:

   | Bundle | Items | Texts per language | Facts | Sources | Consulates | Terms |
   |---|---|---|---|---|---|---|
   | `eval/` | 9 (8 published, 1 withdrawn) | nl 9, fr 9, ar 8, en 8 | 8 (all `fee.*`, incl. a conflict pair, a consulate-only fee and an out-of-force fee) | 2 (licence `unknown`) | 1 (`nl-rotterdam`) | 39 (ar 10, nl 8, fr 8, en 7, ary 6) |
   | `valid/` | 3 (1 withdrawn) | nl 3, fr 1, ar 1 | 1 | 2 | 1 | 3 |

   Golden set `golden.json`: 35 search questions (nl 12, ar 9 of which 3
   Darija, fr 8, en 6) and 8 fact lookups. Red-team set `redteam.json`: 57
   attacks and 16 benign cases.
3. **The platform is technically complete for Phase 3 scope**: schema,
   loader, search, catalogue API, source cards, review report and a basic web
   UI exist and are tested. What is missing is content, the editorial
   organisation around it, a service-oriented structure and several search
   and UI features listed in section 3.

## 2. Status matrix

Legend: **1** fully implemented, **2** partially implemented, **3** designed
only (docs, no code), **4** not present.

| Area | Status | Facts (file references) |
|---|---|---|
| `knowledge.evidence` | 2 | `EvidencePack` (`knowledge/evidence.py:84-182`) with sources, facts, cards, allowed URLs, notices and clarification; caps 6 sources / 6000 chars. Tested, but no runtime caller in `src`: it is the Phase 4 interface. |
| `knowledge.fts` | 1 | Six SQL functions called through `sqlalchemy.func` only (`fts.py:81-169`), 200 ms statement timeout. nl/fr/en/ar use the matching PostgreSQL text-search configuration; every text also gets a `simple` vector. Accent folding (`kn_unaccent`) and Arabic normalisation (`kn_normalise_arabic`, mirrored in `normalise.py:29-43`). |
| Synonyms and transliteration | 2 | `knowledge_terms` with `canonical_key`, kinds synonym/transliteration, languages nl/fr/ar/en/ary; expanded by `knowledge_expand_terms`. Typo tolerance only on terms (trigram similarity >= 0.4, words of 4+ characters); no fuzzy matching on document text although a trigram index on `match_text` exists (P3-R7). |
| `knowledge.output_checks` | 2 | `check_answer` (`output_checks.py:267`) repairs or blocks AI answers (citations, notices, amounts, links, credentials, language). Tested; no runtime caller yet (Phase 4). |
| `answer_texts.json` | 1 | Fixed notices (expired, conflict, secondary_only, under_review), `no_evidence`, `clarify_consulate`, in nl/fr/ar/en. FR/AR native review open (P2-F5). |
| Database model, migration `0003_knowledge` | 1 | 11 global tables without tenant and without RLS (app role SELECT only, written only by the loader): publications, sources, items, item_texts, chunks, facts, citations, terms, consulates, consulate_attributes, consulate_jurisdictions. Tenant tables with forced RLS: `knowledge_reports`, `knowledge_review_reports`. Aggregate table without tenant: `knowledge_report_counts`. |
| Content loader | 2 | `loader.py`: deploy-time, migrations role, advisory lock, idempotent by content hash, one transaction, audit row in the editorial tenant, `--dry-run` without database (run in CI). Four-eyes check: approver required, approver differs from author, approver is a registered reviewer. Never run on real content. Refuses to publish without editorial tenant. Handles are self-declared until CODEOWNERS exists (P3-R4). |
| Source registry | 1 (code) / 4 (content) | Schema and validation complete (`content.py:144-167`, `validate.py:201-219`): licence, allowed uses, rights evidence, content hash, domain allow-list. No real `sources.json`. |
| Lifecycle and review status | 1 | Intervals in `validate.py:55-60`: procedure/faq 180, explanation 365, `fee.*` facts 90, other facts 180, sources 180, opening hours 90 days. Max-interval check at publish time; expiry computed at read time (no expiry job by design). Daily review report job (`review.py:177-217`), a no-op without editorial tenant; no editor screen. |
| Consulate data | 2 | Attributes display_name, physical_city, address, contact, opening_hours; jurisdictions table (`GM####` codes) that must never be derived. Unverified hours or jurisdictions are refused. **No "services offered" attribute.** Fixtures contain only `nl-rotterdam` (Schiedam, pending_review). The other three exist only as codes in the profile and web i18n. |
| Search features | 2 | Filters: consulate, kind; country NL fixed. No language filter (language is the UI language). Ranking: `ts_rank_cd` + 0.5 x simple rank, status and freshness weighting, max 2 chunks per item, 6 results, any-word fallback pass. No-result: empty list. Clarification only for consulate-specific facts. |
| Citations and source cards | 1 | Source cards built from the register only, never from model output (`catalogue.py:61-72, 197-220`). Citations with locator in DB. Web component `SourceCards`. |
| Rights and provenance | 2 | Rights classes R1-R6, policy allows R1-R3 (P3-D12); quotation needs permission. Private source snapshots: **3, designed only**, blocked by Q-K2. |
| Service taxonomy | 4 | Items have kind (procedure/explanation/faq) and scope, but no service key, no structured document list and no structured step list. |
| HTTP API | 1 | `/v1/tenants/{tenant_id}/knowledge`: `POST /search`, `GET /items/{id}`, `GET /facts/{key}`, `GET /consulates`, `GET /consulates/{code}` (permission `marocassist.knowledge:read`); `POST /reports` (`:report`, user sessions only). |
| Web UI | 2 | Search page with consulate filter (default from profile), result snippets and source cards; item page with status notice, superseded link, language fallback, last-verified date, report form; consulates page. No language or kind filter, no service browsing, facts not shown (`readFact` unused). |
| Darija | 2 | Term language `ary`, always included in term expansion; sanitiser knows Darija injection phrases; 3 golden questions. Darija is not an item-text or UI language. |
| Multilingual model | 2 | One item, one text per language, each with its own status, verification date, four-eyes review and `ai_assisted` flag. No source-language or translation-of link, no separate translation reviewer. |
| Evaluation | 2 | recall@6 (gate >= 0.85 per language), MRR, fact accuracy, stale leakage, p95 latency. **No precision@6, no no-result rate, no wrong-consulate rate, no citation-correctness metric.** 35 golden questions against a target of 150. |
| Import-linter | 1 | No direct SQLAlchemy/psycopg except `knowledge.loader` and `knowledge.fts`; no runtime module imports the loader; accounts, copilot and knowledge are independent. |
| RLS and tenant isolation | 1 | Only the reports tables hold tenant data (forced RLS via `tenant_session_scope`); purge removes them. |
| Editorial tenant | 3 | Decided (P3-D10); code expects `MAROCASSIST_EDITORIAL_TENANT_ID`; tenant not created. |
| Second reviewer | 4 | P3-D3 open; no person appointed. |
| Branch protection / CODEOWNERS | 4 | P2-F7 open (owner action). |
| Automated change detection | 3 | P3-D4 off; revisit after Q-K2. |
| Public (anonymous) catalogue | 3 | P3-D8: authenticated only in Phase 3. |

## 3. What is missing, by theme

1. **Content**: zero real items, facts, sources, consulates, terms.
2. **People and process**: second reviewer, editorial tenant, CODEOWNERS,
   branch protection, legal answers Q-K1, Q-K2, Q-K5, Q-K6.
3. **Service structure**: no service key, document checklist or step list as
   structured data; users cannot browse "services".
4. **Consulate completeness**: no services-per-consulate attribute; three of
   four consulates have no fixture; known address and e-mail conflicts (see
   the catalogue).
5. **Search quality**: no fuzzy matching on body text, no Darija item texts,
   small term list, no precision, no-result or wrong-consulate metrics,
   golden set 35 of 150.
6. **Product UI**: no service browser, no language or kind filter, facts and
   fees not displayed, no step-by-step layout.
7. **Translation governance**: no source-language link, no separate
   translation reviewer, no Darija text policy.
8. **Editor tooling**: no screen for the daily review report.

## 4. Verification of this audit

- Code facts were read from the repository by a read-only audit; tests were
  not re-run for this document. The last recorded full run (Phase 4 WP B,
  2026-12-09) passed 883 backend unit tests and 138 integration tests.
- Production extension support (`pg_trgm`, `unaccent`) remains unchecked
  (D-10).
