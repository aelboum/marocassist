# Multilingual strategy

Status: 2026-12-09. Design only. Builds on the existing model: one item, one
text per language (`knowledge_item_texts`, primary key item + language),
each text with its own status, verification date, four-eyes review and
`ai_assisted` flag (`validate.py:264-272`). ADR-0007 is not changed.

## 1. Languages and their role

| Language | Code | Role today | Proposed role |
|---|---|---|---|
| Dutch | `nl` | Item text, UI, search | **Source language** for own explanations; first to be reviewed and published |
| French | `fr` | Item text, UI, search | Full translation; also the language of most Moroccan official documents |
| Modern Standard Arabic | `ar` | Item text, UI, search (Arabic normalisation) | Full translation; official terms as used by Moroccan authorities |
| Moroccan Arabic (Darija) | `ary` | Search terms only (synonyms, transliterations) | **Search language** now; optional short spoken-style explanations later (K-D3) |
| English | `en` | Item text, UI, search | Unchanged (secondary) |

## 2. Separating official content from explanation

| Layer | What it is | Language rule |
|---|---|---|
| Official source content | The page of the authority (often French or Arabic) | Never copied. Linked through source cards. Short quotes only with permission (Q-K1). |
| Facts | Fees, deadlines, validity, age limits, document names as typed values | **Language-neutral values** stored once (`knowledge_facts`). Every language renders the same value; no translator retypes an amount or a deadline. |
| Official terms | Names of documents and procedures (CNIE, immatriculation consulaire, acte de naissance, adoul, kafala, exequatur) | Fixed glossary per language (section 4); the original term is shown next to the translation the first time it appears |
| Own Dutch explanation | Editor's own words, reviewed against the source | Source text for translations |
| French, Arabic explanation | Translation of the approved Dutch text | Must not add, remove or soften conditions |
| Darija explanation (optional) | Plain spoken-style summary for orientation | Must link to the full text and contain no facts other than rendered fact values |

## 3. Translation workflow

1. Dutch text approved (content review, CONTENT_GOVERNANCE section 5).
2. Translator drafts the French or Arabic text **from the approved Dutch
   version**, using the glossary. Machine or AI assistance is allowed only
   as a draft aid and sets `ai_assisted: true`.
3. Automatic checks before review (proposed, KB-5):
   - every number, date and amount in the text equals a referenced fact
     value (same idea as the amount check in `output_checks.py`);
   - every glossary term of the source text has its fixed rendering;
   - the same set of steps and documents (count of list entries) as the
     source text;
   - no URL that is not on the domain allow-list.
4. Independent translation review by a native-level reviewer who did not
   translate, comparing meaning step by step with the Dutch source.
5. The text is published with its own `verified_at`; until then it is
   `pending_review` and the UI falls back to the Dutch text with a language
   notice (existing behaviour).
6. When the Dutch source changes, every translation of that item returns to
   `pending_review` automatically (proposed: source-language hash on each
   translation, KB-5).

**AI rule.** Automatic or AI translation can never publish, and can never
change a fact. Facts are not part of the translated text, the `ai_assisted`
flag forces human approval, and the checks in step 3 refuse a mismatch.

## 4. Glossary (seed, to be completed by translators)

| Concept | nl | fr | ar | ary (search) |
|---|---|---|---|---|
| Passport | paspoort | passeport | جواز السفر | الباسبور, l-passport, basbor |
| National ID card | Marokkaanse identiteitskaart (CNIE) | carte nationale d'identité électronique (CNIE) | البطاقة الوطنية للتعريف الإلكترونية | لاكارط, la carte, l-kart |
| Consular registration | consulaire inschrijving | immatriculation consulaire | التسجيل القنصلي | التسجيل فالقنصلية, tasjil |
| Birth certificate | geboorteakte | acte de naissance | رسم الولادة | عقد الزيادة, 3a9d ziyada |
| Family booklet | trouwboekje / familieboekje | livret de famille | الدفتر العائلي | الكناش, l-kounach |
| Power of attorney | volmacht | procuration | وكالة | الوكالة, wakala |
| Legalisation | legalisatie | légalisation | المصادقة على الإمضاء | تصحيح الإمضاء, tas7i7 l-imda |
| Repatriation of remains | repatriëring van het lichaam | rapatriement de la dépouille | نقل الجثمان | نقل الميت للبلاد |
| Notary-witnesses | adoul | adoul | العدول | العدول, l-3doul |

The Darija column is for search expansion only. All Arabic and Darija
entries are drafts and need native review (P2-F5).

## 5. Darija

Facts:

- Darija has no standard spelling. Users write it in Arabic script and in
  Latin script with digits for Arabic sounds (`3` for ع, `7` for ح, `9` for
  ق), and mix in French words (`la carte`, `passport`, `rendez-vous`).
- The existing term table already supports `ary` synonyms and
  transliterations and always includes them in query expansion.

Proposal:

1. **Now (no schema change):** treat Darija as a search language. Build a
   reviewed term list of at least 150 Darija entries (Arabic and Latin
   script) mapped to canonical keys; add Darija questions to the golden set
   (see [SEARCH_EVALUATION_PLAN](SEARCH_EVALUATION_PLAN.md)). Results are
   shown in the user's UI language.
2. **Later (K-D3, schema change):** allow `ary` item texts as short
   orientation summaries, written by a native speaker, always linking to
   the full text. Requires adding `ary` to the item-text language check and
   to `LANGS`, and a decision on whether Darija is a UI language.
3. Never generate Darija text automatically for publication.

## 6. Decisions needed

| ID | Decision | Recommendation |
|---|---|---|
| K-D3 | Darija as an item-text language (orientation summaries) | Not now; first prove the search-language approach; revisit after the first content release |
| K-D4 | Dutch as the single source language | Yes; French as second source language only for content an editor writes in French first |
| K-D5 | Separate translation reviewer and source-language hash per text | Yes (KB-5) |
