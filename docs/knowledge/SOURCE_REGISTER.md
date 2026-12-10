# Source register (research record)

Status: 2026-12-09. Read-only desk research. This register prepares the
future `knowledge/sources.json`; it is **not** that file. Each source must be
re-read by an editor before it is registered, and its rights status must be
confirmed by the legal answers in section 3.

Field mapping to the loader schema (`content.py:144-167`): ID becomes
`source_id`, rights status becomes `licence` plus `allowed_use`, and evidence
of rights becomes `rights_evidence_ref`.

## 1. Rules for every source

1. Official sources only for facts. Third-party sites (directories, blogs,
   travel agencies, forums, news) may prompt a check, never support a claim.
2. Record per source: URL, organisation, title, publication or change date
   when shown, date read, claims supported, rights status, verification
   status.
3. Link and paraphrase. No copying of full pages, forms or protected text.
   Short quotations only with permission or an open licence (rights classes,
   P3-D12).
4. No scraping, no unauthorised API, no proxy that disguises the origin. A
   source that refuses automated access is read by a person in a browser.
5. Private snapshots of page text are not stored until Q-K2 is answered; the
   register keeps URL, title, date read, content hash and notes only.

## 2. Register

Verification: **reached** = page loaded on 2026-12-09; **snippet** = only
seen in search results; **unreachable** = error noted.

### 2.1 Dutch official sources

| ID | URL | Organisation | Title | Date shown | Read | Claims supported | Rights status | Verification |
|---|---|---|---|---|---|---|---|---|
| S-RO | https://www.rijksoverheid.nl/onderwerpen/ambassades-consulaten-en-overige-vertegenwoordigingen/overzicht-landen-en-gebieden/marokko | Rijksoverheid (BZ) | Marokko: ambassades, consulaten en overige vertegenwoordigingen | none (newest dated entry 15-02-2024) | 2026-12-09 | Names, addresses, phones, e-mails of the embassy and four consulates-general | Not confirmed; Rijksoverheid content is reported to be reusable, page terms not checked (Q-K5) | reached |
| S-GOVNL | https://www.government.nl/topics/embassies-consulates-and-other-representations/overview-countries-and-regions/morocco | Government of the Netherlands | Morocco (English mirror of S-RO) | none | 2026-12-09 | Same as S-RO | Same as S-RO | reached |
| S-NLWW-MA | https://www.netherlandsworldwide.nl/legalisation/foreign-documents/morocco | BZ (NetherlandsWorldwide) | Legalising Moroccan documents | published 26-10-2021, updated 16-04-2025 | 2026-12-09 | Apostille for Moroccan documents used in NL; translation rules | Not checked | reached |
| S-NLWW-AP | https://www.netherlandsworldwide.nl/legalisation/where-get-apostille | BZ (NetherlandsWorldwide) | Where to get an apostille | updated 07-05-2026 | 2026-12-09 | Dutch apostille from district courts | Not checked | reached |
| S-NLWW | https://www.nederlandwereldwijd.nl/landen/marokko | BZ | Onderwerpen A-Z (Marokko) | modified 14-11-2025 | 2026-12-09 | Nothing on Moroccan consulates in NL (covers Dutch services abroad) | BZ named as rights holder; no reuse link | reached, not useful |
| S-RO-BIRTH | rijksoverheid.nl, Q&A "aangifte geboorte" and "checklist kind krijgen" | Rijksoverheid | Birth registration | - | 2026-12-09 | Birth notification within 3 days / 3 working days (conflict K-C3) | As S-RO | snippet (direct fetch returned 404) |
| S-RO-DEATH | rijksoverheid.nl, "checklist bij overlijden" | Rijksoverheid | Checklist on death | undated (video 10-04-2024) | 2026-12-09 | Municipality notification; funeral within 6 working days | As S-RO | reached |
| S-BGN | https://business.gov.nl/regulations/transport-mortal-remains/ | Netherlands Enterprise Agency (RVO) | Transport of mortal remains | undated | 2026-12-09 | Death certificate, laissez-passer from the municipality, Strasbourg agreement condition | Not checked | reached |
| S-GMB | https://zoek.officielebekendmakingen.nl/gmb-2025-461358.html | Gemeente Rotterdam | Gemeenteblad: permit application Calandstraat 11 - Consulaat Marokko | 24-10-2025 | 2026-12-09 | Consulate link with Calandstraat 11 in 2025 (conflict K-C1) | Official publication | reached (PDF body not read) |
| S-RSP | rechtspraak.nl apostille page | De Rechtspraak | Apostille | - | 2026-12-09 | Intended: Dutch apostille fee | Not checked | unreachable (HTTP 403) |

### 2.2 Moroccan official sources

| ID | URL | Organisation | Title | Date shown | Read | Claims supported | Rights status | Verification |
|---|---|---|---|---|---|---|---|---|
| S-CMA | https://www.consulat.ma/ | Ministry of Foreign Affairs (MAECAMRE), consular portal | - | - | 2026-12-09 | Intended main source for procedures, documents and per-post pages | Unknown (terms unreadable) | unreachable (firewall rejection); content known only from snippets |
| S-RDV | https://rdv.consulat.ma/ | MAECAMRE | Appointment portal | - | 2026-12-09 | Intended: appointment rules | Unknown | unreachable (firewall rejection) |
| S-DIP | https://www.diplomatie.ma/ | MAECAMRE | - | - | 2026-12-09 | Intended: list of missions, consular news | Unknown | unreachable (firewall rejection) |
| S-MRE | https://www.mre.gov.ma/ (marocainsdumonde.gov.ma redirects here) | Department for Moroccans Resident Abroad (within MAECAMRE per the site) | Homepage, "Guide des prestations consulaires en ligne" | newest news 07-12-2026 | 2026-12-09 | Only links to consulat.ma; nothing NL-specific | Terms of use forbid total or partial reproduction of the site without the ministry's prior authorisation | reached |
| S-IDA | https://www.idarati.ma/ (legal notice `/mentions-legales`, terms `/terms-of-use`) | Ministry of Digital Transition and Administrative Reform | idarati.ma | legal notice updated 14-02-2025 | 2026-12-09 | General administrative procedures; no NL-specific content checked | Legal notice requires prior written authorisation for any reproduction, publication or adaptation of the site | reached |
| S-DGI | https://www.tax.gov.ma/wps/portal/DGI/Vos-impots-procedures/Droits-de-timbre | Direction Générale des Impôts | Droits de timbre | undated (footer 2016) | 2026-12-09 | Passport stamp duty 500 DH; exemption for Moroccans abroad under 18; CNIE 75 DH / 50 DH | Not checked | reached |
| S-DGI-PDF | DGI communiqué "Timbre passeport" (PDF on tax.gov.ma; exact URL to be recorded by the editor) | Direction Générale des Impôts | Timbre passeport | created 26-12-2017 | 2026-12-09 | Passport duty 500 DH from 01-01-2018 (stamps 300 + 200 DH) | Not checked | reached |
| S-ETF | https://etf.tax.gov.ma/ | Direction Générale des Impôts | E-timbre portal | - | 2026-12-09 | Passport e-timbre exists; no price shown | Not checked | reached |
| S-PAS | https://www.passeport.ma/ | DGSN | Passport portal | - | 2026-12-09 | Intended: passport procedure; snippet shows form needs an e-timbre code | Unknown | unreachable (TLS certificate error) |
| S-CNIE | https://www.cnie.ma/ | DGSN | CNIE portal | - | 2026-12-09 | Intended: CNIE pre-application | Unknown | unreachable (connection refused) |
| S-WAT | https://www.watiqa.ma/ | Civil-status certificates portal | - | - | 2026-12-09 | Intended: civil-status extracts | Unknown | unreachable (connection refused) |
| S-DATA | https://www.data.gov.ma/ | Agence de Développement du Digital | Open-data portal | - | 2026-12-09 | No consular dataset known | Unknown (Q-K4) | unreachable (connection refused) |

### 2.3 Third-party sources (never used as evidence)

Embassy directories, consulate-info sites, Moroccan community and news sites
and administrative-guide blogs were seen in search results. They are listed
in the research notes only to explain conflicts K-C1 to K-C6 in the
[catalogue](CONSULAR_SERVICES_CATALOG.md). They are not registered.

## 3. Rights status and legal questions

| Question | Text (from `docs/phase-3/OWNER_ACTIONS.md` section 5) | Effect on this register |
|---|---|---|
| Q-K1 | May we paraphrase official procedure information in our own words, with citations and links, without authorisation, given that idarati.ma reserves reproduction rights? Does a quotation right allow short verbatim quotes? | Decides whether any S-CMA, S-MRE, S-IDA, S-DGI content may be paraphrased. Until answered, Moroccan sources are `licence: unknown`, `allowed_use: [link, cite_fact]` at most, and nothing is published. |
| Q-K2 | May we keep private, non-published snapshots of official pages for provenance and change detection? | Until answered: no snapshots, only URL, title, date, hash, notes. |
| Q-K5 | May we reuse consulate addresses and contact details from rijksoverheid.nl pages? Are these unprotected facts? | Decides S-RO and S-GOVNL reuse for consulate attributes. |
| Q-K6 | Does Moroccan law 09-08 apply to our processing (EU controller, EU processing, users who are Moroccan nationals in NL)? | No direct effect on sources; affects reports and accounts. |

Additional observation for counsel: S-MRE's terms forbid "total or partial
representation" of the site without prior authorisation, in terms similar to
S-IDA. Q-K1 should cover both.

## 4. Owner and editor actions

| ID | Action | Who |
|---|---|---|
| O-1 | Open S-CMA, S-RDV, S-DIP, S-PAS, S-CNIE, S-WAT, S-DATA from a residential network in a browser; save the terms and the NL-relevant pages; record URLs and dates. | Owner or editor |
| O-2 | Ask the four consulates in writing to confirm address, hours, jurisdiction and services (resolves K-C1, K-C2, K-C6). | Owner |
| O-3 | Request written reuse permission from MAECAMRE / the MRE department for paraphrase with citation (supports Q-K1). | Owner |
| O-4 | Check the reuse terms of S-RO, S-NLWW-*, S-BGN and S-DGI and record them as rights evidence. | Editor |
