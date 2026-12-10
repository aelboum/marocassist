# Knowledge base security review

Status: 2026-12-09. Review of the existing knowledge module (Phase 3) and of
the changes proposed in
[KNOWLEDGE_BASE_IMPLEMENTATION_PLAN](KNOWLEDGE_BASE_IMPLEMENTATION_PLAN.md).
It complements `docs/phase-3/PHASE3_SECURITY_REVIEW.md` and does not repeat
its findings unless their state changed.

## 1. Assets

| Asset | Why it matters |
|---|---|
| Published knowledge (items, facts, consulate data) | Wrong or tampered information can cost users money, appointments or legal rights |
| Source register and rights evidence | Legal exposure if content is reused without right |
| User queries and reports | Personal context (for example a death in the family); tenant data |
| Editorial tenant and loader role | Control over what all users see |
| Drafts of real content | Public once in this repository |

## 2. Threats and controls

| ID | Threat | Existing control | Gap / proposal | Severity |
|---|---|---|---|---|
| K-T1 | Real drafts leak before approval because the repository is public | `knowledge/README.md` forbids real content | Private drafting workspace (K-D1); CI check that refuses non-`fixture.` IDs under `knowledge/` until a release flag is set by the owner | High |
| K-T2 | Malicious or careless content change merged without independent review | Loader four-eyes check on manifest handles | Handles are self-declared (P3-R4); branch protection and CODEOWNERS (P2-F7) are required before real content | High |
| K-T3 | Rights infringement (copying protected official text) | Rights classes; policy allows R1-R3; quotes need permission; idarati.ma and mre.gov.ma terms recorded | Legal answers Q-K1, Q-K2; reviewer checks paraphrase distance | High until Q-K1 |
| K-T4 | Wrong or outdated fee or procedure harms a user | Review intervals, expiry at read time, status notices, conflict notices, fact validity windows, user reports | Earlier review on known change (Finance Law, reforms); KB-1 stale metrics | Medium |
| K-T5 | Impersonation: a fake consulate e-mail or phone shown as official | Only registered sources; single-source label (P3-D5) | Two official addresses are consumer mail domains; display only after Moroccan cross-check (K-D7); never prefill personal data in `mailto:` links | Medium |
| K-T6 | Link to a malicious or look-alike domain | Domain allow-list in validation; source cards from the register only | Allow-list accepts any subdomain (P3-R9): restrict to listed hosts | Medium |
| K-T7 | Query privacy | Search is `POST` (query not in URLs or access logs); aggregate analytics only (P3-D9); no query storage | Keep the 150-question evaluation on fictional questions only; never replay real queries for evaluation | Low |
| K-T8 | Personal data in reports | Reports carry reason codes only, no free text; tenant tables with forced RLS; purge on account deletion | KB-7 editor view must show counts and item IDs only, never reporter identity | Low |
| K-T9 | Search abuse or denial of service | Query max 256 characters, 200 ms statement timeout, 503 on timeout, 6 results | The trigram fallback (KB-3) must run under the same timeout and only on empty results; confirm platform rate limits cover `/knowledge/search` | Low |
| K-T10 | Prompt injection via content into the later assistant | `sanitise.py` (incl. Darija phrases), untrusted-content rules, evidence pack escaping, output checks | Translation checks (KB-5) also flag instructions or hidden characters in texts | Medium (Phase 4) |
| K-T11 | Unicode tricks (hidden characters, mixed scripts) in content or queries | Normalisation for Arabic; hidden-character check in output checks | Add the hidden-character check to the loader for item texts and terms | Low |
| K-T12 | Translation changes meaning (deadline, condition, amount) | `ai_assisted` flag forces approval; per-text review | Facts rendered from values; numeric and step-count checks; separate translation reviewer (KB-5) | Medium |
| K-T13 | Loader or editorial tenant misuse | Loader runs with the migrations role at deploy time only; app role is SELECT-only on global tables; audit row per publication | Editorial tenant membership limited to named editors; review membership quarterly | Medium |
| K-T14 | Automated fetching blocked or treated as abuse by Moroccan sites | No scraping; change detection off (P3-D4) | Keep manual reading; no proxies that disguise origin | Low |

## 3. Tenant isolation and RLS

- Global knowledge tables carry no tenant data and no user columns; the
  application role can only read them. This stays true for KB-2 and KB-4:
  service keys and consulate services are global content.
- Tenant tables (`knowledge_reports`, `knowledge_review_reports`) keep
  forced RLS and are reached only through `tenant_session_scope`.
- KB-7 adds no new tenant table; it reads the review reports of the
  editorial tenant through the existing scope.
- No proposed change sends user data to an external service.

## 4. Verdict

No new architectural risk. The knowledge module's security design is sound
for fixture-based development. **Real content must not be published**
before K-T1 and K-T2 are closed (private drafting, CODEOWNERS and branch
protection) and Q-K1 is answered (K-T3). The other findings are
improvements to fold into KB-3, KB-5, KB-6 and KB-7.
