# Consular services catalogue (research record)

Status: 2026-12-09. Desk research, read-only. **This is a research record,
not product content.** Nothing here is loaded into the knowledge base, and
nothing here may be published to users until the blockers in
[CONTENT_GOVERNANCE](CONTENT_GOVERNANCE.md) section 1 are cleared. Values are
recorded so editors know where to start and what still has to be checked.
Every value must be re-verified by an editor on the day of writing and
reviewed by the second reviewer before it enters `knowledge/`.

Sources are referenced by their ID in [SOURCE_REGISTER](SOURCE_REGISTER.md).

## 0. Status values and reachability

Status per information unit:

| Status | Meaning in this record |
|---|---|
| `verified` | Seen on an official page loaded on 2026-12-09. Single-source rows are marked "1 source". |
| `pending_review` | Seen only in a search-engine snippet, on a third-party site, or on one official source that needs a cross-check. |
| `expired` | Official but clearly outdated. |
| `withdrawn` | No longer valid (for example, a dead website). |

Reachability on 2026-12-09 from the research environment: **all Moroccan
consular sources were unreachable**. consulat.ma, rdv.consulat.ma and
diplomatie.ma returned a firewall rejection ("Request Rejected");
passeport.ma a TLS error; cnie.ma, watiqa.ma and data.gov.ma refused the
connection. Every consulat.ma statement below therefore comes from search
snippets and is `pending_review`. Reachable official sources: rijksoverheid.nl,
government.nl, netherlandsworldwide.nl, business.gov.nl, tax.gov.ma,
mre.gov.ma, idarati.ma.

**Owner action (O-1):** open the Moroccan sources from a residential network
in a normal browser, read their terms and the Netherlands-specific pages,
and record the evidence. Do not use proxies that disguise the origin
(`OFFICIAL_DATA_SOURCES.md` section 2).

## 1. Consulates

Display-name rule (P3-D7, unchanged): the consulate code `nl-rotterdam` and
display name "Rotterdam" stay; the physical location is shown as Schiedam.

### 1.1 Amsterdam (`nl-amsterdam`)

| Field | Value | Source | Status |
|---|---|---|---|
| Official name | Consulaat-Generaal van het Koninkrijk Marokko (Amsterdam) | S-RO | verified, 1 source |
| Visiting address | Vondelstraat 65-67, 1054 GK Amsterdam | S-RO, S-GOVNL | verified, Dutch sources only |
| Phone | +31 20 618 17 86 | S-RO | verified, 1 source |
| E-mail | amsterdam@maec.gov.ma | S-RO | verified, 1 source |
| Other contacts | A different e-mail and phone appear in third-party directories; the related website returned HTTP 404 | third-party | pending_review (not to be used) |
| Opening hours | not found | - | - |
| Jurisdiction | not found | - | - |
| Services offered | not found | - | - |

### 1.2 Rotterdam, location Schiedam (`nl-rotterdam`)

| Field | Value | Source | Status |
|---|---|---|---|
| Official name | Consulaat-Generaal van het Koninkrijk Marokko, listed as "(Schiedam)" | S-RO | verified, 1 source |
| Display name | Rotterdam (owner decision P3-D7) | - | decided |
| Physical location | Schiedam | S-RO | verified, 1 source |
| Visiting address | De Brauwweg 38-44, 3125 AE Schiedam | S-RO | verified, 1 source |
| Phone | +31 10 436 61 77 | S-RO | verified, 1 source |
| E-mail | cg-rotterdam@maec.gov.ma | S-RO | verified, 1 source |
| Earlier address | Calandstraat 11, 3016 CA Rotterdam | third-party | expired (presumed); see conflict |
| Website named by third parties | domain does not resolve | third-party | withdrawn |
| Opening hours, jurisdiction, services | not found | - | - |

**Conflict K-C1.** A Rotterdam municipal publication (S-GMB, 24-10-2025)
records a permit application for "Calandstraat 11 - Consulaat Marokko"
received on 18-09-2025. The consulate therefore still had a link with the
Calandstraat building in late 2025. The nature of the work is not stated on
the HTML page. Until a Moroccan source confirms the current public office,
the product must not state whether the office moved or whether both
buildings are used. Show the Schiedam address with its source and
verification date only after an editor confirms it.

### 1.3 Utrecht (`nl-utrecht`)

| Field | Value | Source | Status |
|---|---|---|---|
| Official name | Consulaat-Generaal van het Koninkrijk Marokko (Utrecht) | S-RO | verified, 1 source |
| Visiting address | Kanaalweg 95 D/E, 3533 HH Utrecht | S-RO | verified, 1 source |
| Phone | +31 30 293 44 68 | S-RO | verified, 1 source |
| E-mail | A Gmail address as published by S-RO | S-RO | pending_review: consumer mail domain, needs a Moroccan cross-check before display |
| Other e-mails | Two older addresses in third-party directories | third-party | pending_review, likely expired |
| Opening hours, jurisdiction, services | not found | - | - |

### 1.4 's-Hertogenbosch (`nl-den-bosch`)

| Field | Value | Source | Status |
|---|---|---|---|
| Official name | Consulaat-Generaal van het Koninkrijk Marokko ('s-Hertogenbosch) | S-RO | verified, 1 source |
| Visiting address | Larenweg 46, 5234 KA 's-Hertogenbosch | S-RO | verified, 1 source |
| Conflicting address | Larenweg 52 | third-party | pending_review (conflict K-C2) |
| Phone | +31 73 614 12 99 | S-RO | verified, 1 source |
| E-mail | A Hotmail address as published by S-RO | S-RO | pending_review: consumer mail domain, needs a Moroccan cross-check before display |
| Opening hours, jurisdiction, services | not found | - | - |

### 1.5 Embassy, The Hague (context only)

Oranjestraat 9, 2514 JB 's-Gravenhage (S-RO, verified, 1 source). The
embassy is not one of the four consulates in the product scope.

### 1.6 Consulate-level findings

- **Product rule for e-mail addresses.** Consumer mail domains (Gmail,
  Hotmail) published on an official Dutch page may be genuine, but they are
  also what an impersonator would use. Display them only after a Moroccan
  official cross-check, with the source card, and never as a link that
  prefills personal data (security review, threat K-T7).
- **Opening hours and jurisdiction:** no official source found for any
  consulate. P3-D5 stays: show "not available, check the official source".
- **Choice of post** (`pending_review`, S-CMA snippets and S-DIP news
  snippet): since a reform reported in January 2024, appointments for most
  services can be booked at any consular post regardless of residence;
  civil-status services (birth and death transcription, extracts, family
  booklet) are excluded until a new civil-status implementing text applies.
  If confirmed, this changes which services are "consulate-specific": the
  product would show jurisdiction-bound rules only for civil status and
  consular registration.

## 2. Services

Priority and ordering are explained in section 3. Abbreviations: S = search
snippet only, L = page loaded on 2026-12-09. Fees in Moroccan dirham (DH).
No official consular processing times were found for any service.

### 2.1 Passport (biometric passport)

| Field | Finding | Source | Status |
|---|---|---|---|
| Eligibility | Any Moroccan national, any age, unless a court order forbids it. Validity 5 years; 3 years under age 3. No extension. | S-CMA (S) | pending_review |
| Documents | Adult: up-to-date consular registration and a valid CNIE (or its application receipt). Child under 12: full birth certificate under 6 months old, presented by a parent or guardian. Personal attendance. | S-CMA (S) | pending_review |
| Appointment | Booking through the appointment portal is mandatory for consular services; collection reportedly needs no booking. | S-CMA (S) | pending_review |
| Online start | The passport portal form requires a 16-digit e-timbre code first; the DGI e-timbre portal sells a passport stamp but shows no price and does not say whether foreign cards work. | S-PAS (S), S-ETF (L) | pending_review |
| Fee | Stamp duty 500 DH since 1 January 2018. | S-DGI-PDF (L, dated 2017), S-DGI (L, undated) | verified, official, confirm still current |
| Fee exemption | Passports of Moroccans resident abroad under 18 are exempt from stamp duty. | S-DGI (L, undated) | verified, official; third-party guides contradict it (100 DH for under-12s) |
| Processing time | not found (third parties: 4 to 8 weeks) | third-party | pending_review |
| Differs per consulate | Possibly not, if the "any post" rule applies; not confirmed for NL posts. | - | - |

### 2.2 CNIE (electronic national identity card)

| Field | Finding | Source | Status |
|---|---|---|---|
| Procedure | First application or renewal lodged in person at the consular service of residence, against a dated receipt. | S-CMA (S) | pending_review |
| Documents (renewal) | Two colour photos 3.5 x 4.5 cm, the old card, supporting documents for changes; consular registration needed for renewal or change of address. | S-CMA (S) | pending_review |
| Online start | A pre-application on the CNIE portal is described by third parties; portal unreachable. | third-party | pending_review |
| Fee | 75 DH adult; 50 DH under 12 (issue, renewal, duplicate). | S-DGI (L, undated) | verified, official, confirm still current; third parties say 105 DH |
| Alternative | Residents abroad may also apply at DGSN offices in Morocco with the same documents. | S-CMA (S) | pending_review |
| Processing time | not found | - | - |
| Differs per consulate | Document lists vary between missions abroad; NL lists not seen. | - | - |

### 2.3 Consular registration (immatriculation) and certificates

Added as a separate service because it is a prerequisite for the passport,
CNIE and nationality certificate.

| Field | Finding | Source | Status |
|---|---|---|---|
| Registration | In person; proof of legal residence or an official document with current address. A registration certificate is issued. Cancelled on death, move out of the district or definitive return. | S-CMA (S) | pending_review |
| Life certificate | Listed as a service (individual or collective); no official details seen. | S-CMA (S) | pending_review |
| Residence and other attestations | No official NL-specific details found. | - | - |
| Consular card | No official page found. | - | - |
| Differs per consulate | Yes: registration is tied to the consular district. | - | - |

### 2.4 Birth registration and transcription

| Field | Finding | Source | Status |
|---|---|---|---|
| Dutch side | Register the birth with the municipality of birth within 3 days (one Rijksoverheid page says 3 working days); free; ID needed. | S-RO-BIRTH (S, fetch returned 404) | pending_review (internal conflict K-C3) |
| Moroccan side | The consulate transcribes the Dutch birth certificate into the Moroccan civil register. Declarant in order: father or mother, testamentary guardian, brother, nephew, or a mandated person. | S-CMA (S) | pending_review |
| Documents | Depend on parentage (Moroccan father; Moroccan mother with foreign father; single mother; child born outside marriage). Common: consular registration, family booklet, birth and marriage certificates, declarant's ID. | S-CMA (S) | pending_review |
| Children of a Moroccan mother | Born after 2 April 2007: direct transcription; before that date a nationality certificate first. | S-CMA (S) | pending_review |
| Fee, time | not found | - | - |
| Differs per consulate | Yes: civil status is excluded from the "any post" rule. | - | - |

### 2.5 Marriage and marriage documents

| Field | Finding | Source | Status |
|---|---|---|---|
| Dutch civil marriage | Moroccans married under local law file a copy of the marriage certificate with the consulate. Without two Muslim witnesses on the certificate, adouls at the consulate draw up an annex ("ishhad moulhaq"). | S-CMA (S) | pending_review |
| Adoul marriage at the consulate | Consular registration, request for the family judge's authorisation, ID and birth documents, medical certificate, two male Muslim witnesses; for a mixed marriage a certificate of capacity of the foreign spouse. | S-CMA (S) | pending_review |
| Civil-status certificate for marriage | Full birth certificate under 6 months old and a legalised sworn statement supported by two male Moroccan witnesses. | S-CMA (S) | pending_review |
| Marriage power of attorney | Authentic form or private deed with authenticated signature; principal adult with full capacity. | S-CMA (S) | pending_review |
| Fee, time | not found | - | - |
| Differs per consulate | Whether adoul services exist at each NL post is unconfirmed. | - | - |

### 2.6 Divorce and civil status

| Field | Finding | Source | Status |
|---|---|---|---|
| Dutch divorce | Original judgment and copy, marriage certificate, proof the judgment is final, sworn Arabic translation. Recognition (exequatur) by a Moroccan court where there are financial effects or a possible conflict with public order. | S-CMA (S) | pending_review |
| Divorce certificate | Consular registration, divorce act (original and copy), passport or CNIE. | S-CMA (S) | pending_review |
| Family booklet | Requested by the husband at marriage: copy of CNIE, marriage certificate, 2 photos; duplicate from the issuing registrar. | S-CMA (S) | pending_review |
| Extracts | Full copy from the registrar where the birth was declared or transcribed; online for births in Morocco via watiqa.ma (unreachable). | S-CMA (S) | pending_review |
| Moroccan documents used in NL | Apostille by Moroccan authorities; Arabic documents need a sworn translation (Dutch, English, French or German); French documents need none; translation in Morocco (both apostilled) or in NL (no legalisation). Page updated 16-04-2025. | S-NLWW-MA (L) | verified, 1 source |
| Differs per consulate | Yes: district-bound civil status. | - | - |

### 2.7 Nationality

| Field | Finding | Source | Status |
|---|---|---|---|
| Issuer | The nationality certificate is issued by the competent Moroccan court; apply in Morocco or through the consulate, which forwards the file. | S-CMA (S) | pending_review |
| Documents | Consular registration certificate, CNIE or passport (original and copy), marriage certificate for spouses, family booklet for minors without CNIE, application form. | S-CMA (S) | pending_review |
| Child of Moroccan mother and foreign father | Child's ID, full birth certificate showing parentage, mother's full birth certificate under 6 months old, legalised copy of the mother's ID, 2 photos, marriage certificate if any. | S-CMA (S) | pending_review |
| Note | A passport is not proof of nationality; a consular "certificate of recognition of nationality" exists for urgent use and does not replace the court certificate. | S-CMA (S) | pending_review |
| Fee, time, per-consulate difference | not found | - | - |

### 2.8 Legalisation of documents

| Field | Finding | Source | Status |
|---|---|---|---|
| Signature legalisation at the consulate | For a private deed of a Moroccan in the district: consular registration, original CNIE or passport, the document, signing in person before the officer. | S-CMA (S) | pending_review |
| Certified true copy | Registration if applicable, CNIE or passport, original and photocopy. | S-CMA (S) | pending_review |
| Dutch documents for Morocco | Apostille from a Dutch district court; the document must be signed; another person may apply without formal authorisation. Page updated 07-05-2026. | S-NLWW-AP (L) | verified, 1 source |
| Moroccan documents for NL | See 2.6. | S-NLWW-MA (L) | verified, 1 source |
| Dutch apostille fee | not found (rechtspraak.nl returned HTTP 403) | - | - |

### 2.9 Power of attorney (procuration)

| Field | Finding | Source | Status |
|---|---|---|---|
| Procedure | A signature legalisation at the consulate, signed in person; consulat.ma offers a model document. | S-CMA (S) | pending_review |
| Limit | Powers of attorney for real-estate transactions only before adouls, notaries or lawyers (one mission abroad states it will not handle them). | S-CMA (S), other mission (S) | pending_review |
| Fee | Varies by act; no amount found. | - | - |
| Differs per consulate | Likely, depending on adoul availability. | - | - |

### 2.10 Death and repatriation

| Field | Finding | Source | Status |
|---|---|---|---|
| Dutch side: notification | The municipality must be told (often by the undertaker); funeral within 6 working days. | S-RO-DEATH (L) | verified, 1 source |
| Dutch side: transport abroad | Death certificate; laissez-passer for a corpse from the municipality of death; for countries that did not ratify the 1973 Strasbourg agreement also a certificate naming the deceased and the destination. The page does not say whether Morocco ratified. | S-BGN (L) | verified, 1 source |
| Moroccan side: authorisation | The consulate authorises the transfer of the body: death certificate, copy of CNIE or passport, coffin-sealing certificate, medical certificate of no contagious disease, in duplicate with the coffin; ID documents handed in for cancellation. | S-CMA (S) | pending_review |
| Transcription of the death | At the consular service for the place of death; declarants include son, spouse, parents. | S-CMA (S) | pending_review |
| Cost support | The ministry can pay repatriation for an uninsured deceased whose family is indigent, with proof. | S-CMA (S) | pending_review |
| Differs per consulate | Yes: the post for the place of death. | - | - |

## 3. Recommended order for adding services

Ranked by user need, how often the service blocks others, and how much
official evidence is reachable today:

1. **Consular registration** (2.3): prerequisite for passport, CNIE and
   nationality; must exist first so other items can link to it.
2. **Passport** (2.1): highest demand; fee verified on an official source.
3. **CNIE** (2.2): high demand; fee verified on an official source.
4. **Death and repatriation** (2.10): urgent need; Dutch side verified.
5. **Birth registration** (2.4): frequent need.
6. **Legalisation and apostille** (2.8) with **power of attorney** (2.9):
   Dutch side verified.
7. **Marriage** (2.5), 8. **Divorce and civil status** (2.6),
   9. **Nationality** (2.7), 10. **Other attestations** (2.3, remainder).

The first content release should cover services 1 to 4 in Dutch, with
French and Arabic after review (see
[MULTILINGUAL_STRATEGY](MULTILINGUAL_STRATEGY.md)).

## 4. Open conflicts

| ID | Conflict | Resolution path |
|---|---|---|
| K-C1 | Rotterdam: Schiedam address (S-RO) vs 2025 permit for Calandstraat 11 | Moroccan official source or written confirmation from the consulate |
| K-C2 | 's-Hertogenbosch: Larenweg 46 (S-RO) vs 52 (third-party) | Moroccan official source; keep 46 until then |
| K-C3 | Birth notification: "3 days" vs "3 working days" on Rijksoverheid pages | Editor reads both pages and the underlying law text |
| K-C4 | Passport under 18: exempt (DGI) vs 100 DH (third-party) | Current DGI or consulat.ma page; Finance Law of the current year |
| K-C5 | CNIE fee: 75 DH (DGI) vs 105 DH (third-party) | Current DGI or DGSN page |
| K-C6 | Utrecht and 's-Hertogenbosch consumer-domain e-mail addresses | Moroccan official cross-check |
