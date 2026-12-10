# Search evaluation plan

Status: 2026-12-09. Design only. The search architecture stays as decided in
ADR-0007 and P3-D1: PostgreSQL full-text search through SQL functions,
called only from `knowledge.fts`. Embeddings and vector search stay
deferred; section 6 defines when the owner should reconsider, without
changing the ADR now.

## 1. Current state

Update 2026-12-09 (KB-1b and KB-3, local branch, uncommitted): the 150
questions of section 5 are in `backend/tests/fixtures/knowledge/golden_150.json`
(verbatim), the synthetic overlay `fixtures/knowledge/eval_extra/` covers
every service and all four consulates, and
`tests/knowledge_eval_150.py` computes the metrics of section 3. Results:
[KB1B_EVALUATION_RESULTS](KB1B_EVALUATION_RESULTS.md); search changes:
[KB3_SEARCH_QUALITY](KB3_SEARCH_QUALITY.md). The Phase 3 gate below is
unchanged and still passes.

Update 2026-12-09 (KB-3 part 2): two more fixture sets, frozen before the
change: `darija_holdout.json` (33 held-out Darija questions) and
`scope_adversarial.json` (33 questions mixing Dutch and Moroccan documents,
the municipality, unrelated and ambiguous questions). The runner reports
both. `match` gains `out_of_scope`. Results and limits:
[KB3_PART2_RESULTS](KB3_PART2_RESULTS.md); terms for native review:
[DARIJA_NATIVE_REVIEW](DARIJA_NATIVE_REVIEW.md).

- Evaluation code: `knowledge/evaluation.py`; integration test
  `test_knowledge_eval_integration.py` runs the golden set against the
  fixture corpus `fixtures/knowledge/eval/`. KB-1b adds
  `test_knowledge_eval150_integration.py` (150 questions, extended corpus).
- Metrics today: recall@6 (gate >= 0.85 per language), MRR, fact accuracy,
  stale leakage, p95 latency (reported, not gated). The 150-question run
  adds precision@6, direct precision@6, no-result rate, no-direct-match on
  out-of-scope questions, wrong consulate with and without filter,
  withdrawn items, source cards and p50/p95 latency.
- Golden set: 35 search questions and 8 fact lookups, fixture corpus of 9
  items covering 9 topics and one consulate.

## 2. Query phenomena to cover

| Phenomenon | Mechanism today | Gap and proposal |
|---|---|---|
| Dutch queries | `dutch` configuration + `simple` vector | Compound words (identiteitskaart, geboorteakte) are stemmed but not split; add synonyms for common compounds |
| French queries | `french` configuration, accent folding | Abbreviations (CNIE, RDV) as terms |
| Arabic (MSA) | `arabic` configuration, Arabic normalisation | Clitics (و، ب، ل، ال) partly handled by stemming; add terms for main concepts with and without article |
| Darija, Arabic script | Arabic normalisation + `ary` terms | Term list is 6 entries; needs about 150 reviewed entries |
| Darija, Latin script (3, 7, 9 digits) | `ary` transliteration terms | Same; plus French loanwords (la carte, passport) |
| Synonyms | `knowledge_terms` per canonical key | Extend per service (section 4 of MULTILINGUAL_STRATEGY) |
| Spelling mistakes | Trigram >= 0.4 on terms only | Proposal KB-3a: add a trigram fallback on `match_text` (index exists) when the full-text result is empty; P3-R7 |
| Consulate-specific questions | Consulate filter; consulate attributes | Done in KB-3: a consulate named in the query becomes the filter (exactly one name; ambiguous or unknown places give none) |
| Several services in one question | OR fallback pass at half weight | Done in KB-3: two domain terms joined by en/et/and/w/و are searched as either-or in the direct pass |
| Out-of-scope questions | Empty list | Done in KB-3: `match = no_direct_match`, at most three weak suggestions, labelled; KB-3 part 2: Dutch identity documents and registers are `out_of_scope` (no results), the municipality without Moroccan context gets no direct match; 7 of 7 |

## 3. Metrics

All metrics are computed per language (nl, fr, ar, ary) and overall.

| Metric | Definition | Gate |
|---|---|---|
| Recall@6 | Share of answerable questions with at least one expected item in the top 6 | >= 0.85 per language (existing); >= 0.75 for `ary` in the first release |
| Precision@6 | For answerable questions: relevant results / returned results (at most 6). Relevant = an expected item or another item with the same service key and a matching scope | >= 0.60 overall |
| No-result rate | Share of answerable questions with zero results | <= 0.05 |
| Correct no-answer rate | Share of out-of-scope (N) questions with zero results or only items flagged as partial match | >= 0.80 |
| Wrong-consulate rate | Share of results scoped to a consulate other than the question's or the profile's consulate | 0 |
| Stale results | Withdrawn items returned (any rank); expired items ranked above a current item on the same topic | 0 withdrawn; expired rule as existing stale-leakage gate |
| Source-card correctness | Every source card shown for a result belongs to a citation of that item, and its URL is on the domain allow-list | 1.00 |
| MRR, fact accuracy, p95 latency | Existing definitions | Existing gates; p95 reported |

Precision@6 needs the service key on items (gap KB-2). Until then it is
computed with the expected-item list only and reported, not gated.

As implemented in `tests/knowledge_eval_150.py` (KB-1b): a question is
*measurable* when every expected service has an item in the corpus, *partly
measurable* when some have, *no data* when none has, *out of scope* when
the expected service is `none`. Recall@6 counts a question with any
expected item among the first six distinct items; "all expected" needs one
item per expected service. Precision@6 is relevant distinct items over
returned distinct items, 0 for an empty list. "Correct no-answer" is
measured as `match = no_direct_match` (at most three weak suggestions,
each labelled) rather than an empty list.

## 4. Evaluation corpus

The 150 questions need a fixture corpus that covers every service and every
consulate. Proposed extension of `fixtures/knowledge/eval/` (fictional text,
fictional amounts, `fixture.` IDs, licence `unknown`, never real content):

- 11 service items (one per service key) in nl, fr, ar, plus 4 cross-service
  explanations;
- 4 consulates with display names and fictional attributes, one with an
  attribute in `pending_review`;
- at least one expired and one withdrawn item per three services, to test
  stale handling;
- about 150 `ary` terms and 60 nl/fr/ar synonyms.

Fixture text must not paraphrase the real research record; it is written to
look plausible while being obviously fictional (for example "fixture fee:
123 DH").

## 5. Golden question set (150, fictional)

Types: **T** topic, **S** synonym or official term, **Y** spelling mistake
or variant, **F** fee or fact, **C** consulate-specific, **M** several
services, **N** out of scope (no answer expected), **D** Darija in Latin
script. Expected values are service keys; the evaluation file maps them to
fixture item IDs. Consulate codes: `ams` = `nl-amsterdam`, `rot` =
`nl-rotterdam`, `utr` = `nl-utrecht`, `dbo` = `nl-den-bosch`.

Distribution: nl 40, fr 36, ar 36, ary 38 (20 Latin script, 18 Arabic
script). All Arabic and Darija questions need native review (P2-F5) before
the set becomes a gate.

### 5.1 Dutch (40)

| ID | Query | Expected | Consulate | Type |
|---|---|---|---|---|
| nl-01 | hoe verleng ik mijn marokkaanse paspoort | passport | - | T |
| nl-02 | paspoort vernieuwen consulaat | passport | - | T |
| nl-03 | paspoord verlengen marokko | passport | - | Y |
| nl-04 | wat kost een marokkaans paspoort | passport | - | F |
| nl-05 | paspoort aanvragen voor mijn baby | passport | - | T |
| nl-06 | moet ik een afspraak maken voor mijn paspoort | passport | - | T |
| nl-07 | CNIE aanvragen | cnie | - | S |
| nl-08 | marokkaanse id kaart verlopen wat nu | cnie | - | T |
| nl-09 | pasfoto eisen marokkaanse identiteitskaart | cnie | - | T |
| nl-10 | indentiteitskaart vernieuwen | cnie | - | Y |
| nl-11 | inschrijven bij het marokkaanse consulaat | consular_registration | - | T |
| nl-12 | bewijs van consulaire inschrijving | consular_registration | - | S |
| nl-13 | geboorte kind laten registreren in marokko | birth | - | T |
| nl-14 | baby geboren in nederland marokkaanse papieren | birth | - | T |
| nl-15 | geboorteakte laten overschrijven consulaat | birth | - | S |
| nl-16 | getrouwd bij de gemeente moet ik dat melden bij marokko | marriage | - | T |
| nl-17 | trouwen bij het consulaat met adoul | marriage | - | S |
| nl-18 | bewijs ongehuwd zijn voor trouwen in marokko | marriage | - | T |
| nl-19 | scheiding in nederland erkennen in marokko | divorce_civil_status | - | T |
| nl-20 | familieboekje kwijt | divorce_civil_status | - | T |
| nl-21 | uittreksel geboorteakte marokko aanvragen | divorce_civil_status | - | T |
| nl-22 | bewijs marokkaanse nationaliteit | nationality | - | T |
| nl-23 | marokkaanse nationaliteit kind via moeder | nationality | - | T |
| nl-24 | handtekening legaliseren bij consulaat | legalisation | - | T |
| nl-25 | apostille nederlandse geboorteakte voor marokko | legalisation | - | T |
| nl-26 | marokkaanse akte vertalen voor de gemeente | legalisation | - | T |
| nl-27 | volmacht voor familie in marokko | power_of_attorney | - | T |
| nl-28 | volmacht huis verkopen marokko | power_of_attorney | - | T |
| nl-29 | levensbewijs voor pensioen marokko | attestations | - | T |
| nl-30 | overleden vader begraven in marokko | death_repatriation | - | T |
| nl-31 | lichaam overbrengen naar marokko papieren | death_repatriation | - | T |
| nl-32 | overlijden doorgeven aan consulaat | death_repatriation | - | T |
| nl-33 | adres consulaat amsterdam | consulate | ams | C |
| nl-34 | consulaat rotterdam waar is het | consulate | rot | C |
| nl-35 | openingstijden consulaat den bosch | consulate | dbo | C |
| nl-36 | telefoonnummer marokkaans consulaat utrecht | consulate | utr | C |
| nl-37 | paspoort en identiteitskaart tegelijk aanvragen | passport, cnie | - | M |
| nl-38 | kind geboren paspoort en inschrijving regelen | birth, passport, consular_registration | - | M |
| nl-39 | nederlands paspoort verlengen bij gemeente | none | - | N |
| nl-40 | visum marokko voor nederlandse partner | none | - | N |

### 5.2 French (36)

| ID | Query | Expected | Consulate | Type |
|---|---|---|---|---|
| fr-01 | renouveler passeport marocain aux Pays-Bas | passport | - | T |
| fr-02 | prix du passeport biométrique | passport | - | F |
| fr-03 | pasport marocain enfant mineur | passport | - | Y |
| fr-04 | rendez-vous consulat pour passeport | passport | - | T |
| fr-05 | demande CNIE au consulat | cnie | - | S |
| fr-06 | renouvellement carte nationale photos | cnie | - | T |
| fr-07 | carte nationale perdue à l'étranger | cnie | - | T |
| fr-08 | immatriculation consulaire documents | consular_registration | - | T |
| fr-09 | certificat d'immatriculation | consular_registration | - | S |
| fr-10 | transcription acte de naissance au consulat | birth | - | S |
| fr-11 | déclarer la naissance de mon fils | birth | - | T |
| fr-12 | enfant de mère marocaine et père néerlandais | birth, nationality | - | M |
| fr-13 | transcrire un mariage civil néerlandais | marriage | - | T |
| fr-14 | acte de mariage adoulaire au consulat | marriage | - | S |
| fr-15 | certificat de célibat | marriage | - | S |
| fr-16 | divorce prononcé aux Pays-Bas exequatur | divorce_civil_status | - | T |
| fr-17 | duplicata livret de famille | divorce_civil_status | - | T |
| fr-18 | copie intégrale acte de naissance | divorce_civil_status | - | T |
| fr-19 | certificat de nationalité marocaine | nationality | - | S |
| fr-20 | légalisation de signature | legalisation | - | S |
| fr-21 | copie certifiée conforme | legalisation | - | S |
| fr-22 | apostille document néerlandais pour le Maroc | legalisation | - | T |
| fr-23 | procuration pour vendre un terrain | power_of_attorney | - | T |
| fr-24 | procuraton consulat modèle | power_of_attorney | - | Y |
| fr-25 | certificat de vie retraite | attestations | - | S |
| fr-26 | attestation de résidence consulat | attestations | - | T |
| fr-27 | rapatriement du corps au Maroc | death_repatriation | - | T |
| fr-28 | autorisation de transfert de dépouille | death_repatriation | - | S |
| fr-29 | transcription du décès au consulat | death_repatriation | - | T |
| fr-30 | frais de rapatriement famille démunie | death_repatriation | - | T |
| fr-31 | adresse consulat général Utrecht | consulate | utr | C |
| fr-32 | consulat de Rotterdam à Schiedam | consulate | rot | C |
| fr-33 | horaires consulat Amsterdam | consulate | ams | C |
| fr-34 | passeport et CNIE pour mon enfant | passport, cnie | - | M |
| fr-35 | visa Schengen pour les Pays-Bas | none | - | N |
| fr-36 | échange permis de conduire marocain | none | - | N |

### 5.3 Modern Standard Arabic (36)

| ID | Query | Expected | Consulate | Type |
|---|---|---|---|---|
| ar-01 | تجديد جواز السفر المغربي في هولندا | passport | - | T |
| ar-02 | كم رسوم جواز السفر البيومتري | passport | - | F |
| ar-03 | جواز سفر لطفل قاصر | passport | - | T |
| ar-04 | موعد القنصلية لجواز السفر | passport | - | T |
| ar-05 | البطاقة الوطنية للتعريف الإلكترونية | cnie | - | S |
| ar-06 | الوثائق المطلوبة لتجديد البطاقة الوطنية | cnie | - | T |
| ar-07 | ضياع البطاقة الوطنية | cnie | - | T |
| ar-08 | التسجيل القنصلي | consular_registration | - | S |
| ar-09 | شهادة التسجيل القنصلي | consular_registration | - | S |
| ar-10 | تسجيل ولادة طفل في القنصلية | birth | - | T |
| ar-11 | نسخ رسم الولادة الهولندي | birth | - | S |
| ar-12 | تسجيل عقد الزواج المدني | marriage | - | T |
| ar-13 | عقد الزواج العدلي في القنصلية | marriage | - | S |
| ar-14 | شهادة العزوبة | marriage | - | S |
| ar-15 | الاعتراف بحكم الطلاق الأجنبي | divorce_civil_status | - | T |
| ar-16 | نسخة ثانية من الدفتر العائلي | divorce_civil_status | - | T |
| ar-17 | نسخة كاملة من رسم الولادة | divorce_civil_status | - | T |
| ar-18 | شهادة الجنسية المغربية | nationality | - | S |
| ar-19 | جنسية طفل من أم مغربية | nationality | - | T |
| ar-20 | المصادقة على الإمضاء | legalisation | - | S |
| ar-21 | الأبوستيل لوثيقة هولندية | legalisation | - | T |
| ar-22 | ترجمة وثيقة مغربية للبلدية | legalisation | - | T |
| ar-23 | وكالة لبيع عقار في المغرب | power_of_attorney | - | T |
| ar-24 | وكاله في القنصليه | power_of_attorney | - | Y |
| ar-25 | شهادة الحياة للتقاعد | attestations | - | S |
| ar-26 | شهادة السكنى | attestations | - | S |
| ar-27 | نقل جثمان متوفى إلى المغرب | death_repatriation | - | T |
| ar-28 | رخصة نقل الجثة للدفن | death_repatriation | - | S |
| ar-29 | تسجيل الوفاة في القنصلية | death_repatriation | - | T |
| ar-30 | عنوان القنصلية العامة في أمستردام | consulate | ams | C |
| ar-31 | القنصلية المغربية في روتردام | consulate | rot | C |
| ar-32 | مواعيد عمل القنصلية في أوتريخت | consulate | utr | C |
| ar-33 | رقم هاتف قنصلية دن بوش | consulate | dbo | C |
| ar-34 | جواز السفر والبطاقة الوطنية معا | passport, cnie | - | M |
| ar-35 | تأشيرة شنغن | none | - | N |
| ar-36 | رخصة السياقة المغربية في هولندا | none | - | N |

### 5.4 Darija (38)

Latin script (20):

| ID | Query | Expected | Consulate | Type |
|---|---|---|---|---|
| ary-01 | kifach njadded l passport | passport | - | D |
| ary-02 | chhal kaykllef l passport | passport | - | D, F |
| ary-03 | passport l weldi sghir | passport | - | D |
| ary-04 | rendez-vous dyal l consulat l passport | passport | - | D |
| ary-05 | bghit ndir la carte nationale | cnie | - | D |
| ary-06 | la carte salat lia chno ndir | cnie | - | D |
| ary-07 | tswira dyal la carte | cnie | - | D |
| ary-08 | kifach ntsajjel f l consulat | consular_registration | - | D |
| ary-09 | zadat lia bent kifach nsjjelha | birth | - | D |
| ary-10 | tzawwejt f hollanda bghit nsjjel zwaj | marriage | - | D |
| ary-11 | 3a9d zwaj 3nd l3doul f l consulat | marriage | - | D |
| ary-12 | tla9t f hollanda wach khassni ndir chi haja f lmghrib | divorce_civil_status | - | D |
| ary-13 | kounach dyal l3ayla daye3 | divorce_civil_status | - | D |
| ary-14 | chahadat l jinsiya | nationality | - | D |
| ary-15 | tas7i7 l imda | legalisation | - | D |
| ary-16 | wakala l khouya bach ybi3 l ard | power_of_attorney | - | D |
| ary-17 | chahadat l 7ayat dyal retraite | attestations | - | D |
| ary-18 | bghina nddiw l mayt l lblad | death_repatriation | - | D |
| ary-19 | fin kayn l consulat f utrecht | consulate | utr | D, C |
| ary-20 | consulat dyal rotterdam fin wla | consulate | rot | D, C |

Arabic script (18):

| ID | Query | Expected | Consulate | Type |
|---|---|---|---|---|
| ary-21 | كيفاش نجدد الباسبور | passport | - | T |
| ary-22 | شحال كيسوا الباسبور | passport | - | F |
| ary-23 | بغيت ندير لاكارط | cnie | - | S |
| ary-24 | لاكارط ديالي سالات | cnie | - | T |
| ary-25 | كيفاش نتسجل فالقنصلية | consular_registration | - | T |
| ary-26 | تزاد ليا ولد كيفاش نسجلو | birth | - | T |
| ary-27 | تزوجت فهولندا خاصني نسجل الزواج | marriage | - | T |
| ary-28 | العدول فالقنصلية | marriage | - | S |
| ary-29 | الطلاق ديال هولندا واش كيتقبل فالمغرب | divorce_civil_status | - | T |
| ary-30 | ضاع ليا الكناش | divorce_civil_status | - | S |
| ary-31 | الجنسية لولادي من مي مغربية | nationality | - | T |
| ary-32 | تصحيح الإمضاء فالقنصلية | legalisation | - | S |
| ary-33 | بغيت نعطي الوكالة لختي | power_of_attorney | - | T |
| ary-34 | شهادة الحياة ديال لاروطريت | attestations | - | T |
| ary-35 | مات بابا بغينا ندفنوه فالبلاد | death_repatriation | - | T |
| ary-36 | القنصلية ديال أمستردام فين جات | consulate | ams | C |
| ary-37 | الباسبور ولاكارط بجوج | passport, cnie | - | M |
| ary-38 | الفيزا ديال هولندا | none | - | N |

## 6. Procedure and the trigger for reconsidering ADR-0007

1. **Baseline**: run the 150 questions against the extended fixture corpus
   with today's code; record every metric per language. Done: KB-1 on the
   Phase 3 corpus, and KB-1b (old and new code on both corpora).
2. **Improve within ADR-0007**: terms and synonyms, trigram fallback on
   `match_text`, consulate hint (KB-3). Re-run after each change; every
   change must keep or improve all gates.
3. **Real content**: once published, the editors' golden set (same format,
   real items) replaces the fixture expectations for release gating. The
   fixture set stays as a regression test.
4. **Reconsider vector search only if**, after step 2 and on real content,
   recall@6 stays below its gate in any language for two consecutive
   releases, or the no-result rate stays above 0.05. The owner then decides
   whether to open a new ADR; ADR-0007 is not edited.

Every run uses fictional questions and fixtures only; no user query is
stored (P3-D9: aggregate analytics only).
