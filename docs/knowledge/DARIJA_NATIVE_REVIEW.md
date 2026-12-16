# Darija and Arabic search terms: native-speaker review sheet (KB-3.7)

Status: **NOT REVIEWED.** No native speaker has seen this sheet yet. Every
meaning below is the developer's understanding, written down so that a
native speaker of Moroccan Arabic can confirm, correct or reject it. Nothing
here is production content: the "added" terms exist only in the test overlay
`backend/tests/fixtures/knowledge/eval_extra/terms.json`.

How to review: for each row, mark **OK**, **wrong** (with the right meaning)
or **unsure**, and add other spellings people really use. Rows marked wrong
are removed from the overlay and the code before KB-2 copies any term into
the production term table.

Categories:
- **Confirmed (developer)**: the developer considers the meaning certain; the
  term was added to the test overlay or the code. Still needs native review.
- **Probable**: the meaning is likely, but depends on context or could be
  confused with another service. Not added.
- **To validate**: meaning or usage unknown to the developer. Not added.

## 1. Confirmed by the developer (added; needs review)

### 1.1 Terms (test overlay, canonical key = service)

| Search word | Script | Expected meaning | Normalisation | Proposed synonym of | Ambiguity |
|---|---|---|---|---|---|
| baspor | Latin | passport (spelling of basbor) | none | passport | none known |
| passpor | Latin | passport | none | passport | none known |
| lakarte | Latin | identity card (la carte), spelling of lakart | none | national_id | "la carte" could in theory be any card; in Darija usage it is the national identity card |
| لاكارت | Arabic | the same, with ت instead of ط | none | national_id | as above |
| tzadt, tzadet | Latin | was born (she / I) | none | birth | none known |
| تزادت | Arabic | was born | none | birth | none known |
| zawaj | Latin | marriage (spelling of zwaj) | none | marriage | none known |
| nzowej | Latin | I (will) marry | none | marriage | none known |
| نتزوج | Arabic | I (will) marry | none | marriage | none known |
| تزوج | Arabic (MSA) | he married | none | marriage | none known |
| jensiya | Latin | nationality (spelling of jinsiya) | none | nationality | none known |
| talaq | Latin | divorce | none | divorce | none known |
| طلاق | Arabic | divorce (without the article) | none | divorce | none known |
| twffa | Latin | he died | none | death | none known |
| توفي | Arabic | he died | none | death | none known |

### 1.2 Rules in the search code (`backend/src/marocassist/knowledge/normalise.py`)

| Search word | Script | Expected meaning | Proposed normalisation | Ambiguity |
|---|---|---|---|---|
| lbasbor, lconsulat, lwra9, l3doul | Latin | the + noun, written together | the form without l is also searched (basbor, consulat, ...) when l is followed by a consonant or digit | a Darija or French word that starts with l + consonant would get a useless extra variant; none known |
| fl, dl, bl | Latin | in the, of the, with the | function word (ignored for relevance) | none known |
| li, lli | Latin | that, who | function word | none known |
| ana | Latin | I | function word | none known |
| khass, khassna | Latin | one must, we must | function word | none known |
| اللي | Arabic | that, who | function word | none known |
| ديالو، ديالها | Arabic | his, her | function word | none known |
| wra9, wraq, وراق، الوراق | both | papers, documents | generic word: names no service | none known |
| hollandi, hollandiya | Latin | Dutch (m, f) | marks a Dutch document ("Dutch passport" is out of scope) | hollanda (the country) is a different word and is not used for this |
| هولندي، هولندية، الهولندي، الهولندية | Arabic | Dutch (m, f) | as above | as above |
| mghrib, lmghrib, maghribi, maghribiya | Latin | Morocco, Moroccan | ties a question to Morocco | none known |

## 2. Probable (not added)

| Search word | Script | Probable meaning | Proposed synonym of | Why not added |
|---|---|---|---|---|
| ntsajjel | Latin | I register (myself) | consular_card (consular registration) | registering for what is only clear from context (f l consulat) |
| نتسجل | Arabic | I register (myself) | consular_card | as above; ary-25 stays a miss |
| tsjil, tasjil, تسجيل | both | registration | (none) | could be consular registration, birth registration or marriage registration |
| nsajjel, nsajlo, nsjjelha, نسجلو | both | I register him / her | birth | registering a child is the usual meaning, but not the only one |
| zyada, الزيادة | both | birth | birth | in Modern Standard Arabic زيادة means "increase" |
| mat | Latin | he died | death | "mat" is also a Dutch and French word (mat, matte) |
| qonsoliya, l9onsoliya, القونصلية | both | consulate (colloquial spellings) | generic word | spelling usage not known with enough certainty |
| rotrit, laretrait | Latin | retirement, pension | pension | spellings not known with enough certainty |
| ndfnoh, دفن | both | burial | death / repatriation | burial is not the same service as repatriation |
| 3a9d, 3aqd | Latin | contract (عقد) | (no service key) | the meaning is certain, but "contract" names no single service (marriage contract, birth certificate) |

## 3. To validate (meaning or usage unknown)

| Search word | Script | Question for the reviewer |
|---|---|---|
| طراكال | Arabic | What does this word mean, and for which document or service is it used? The developer does not know it, so it was not added (assignment KB-3.2 and KB-3.7). |
| lavie, la vie | Latin | Do people say "certificat de vie" or something else in Darija for the life certificate? |
| gemeente in Darija | both | How do Darija speakers in the Netherlands write the municipality (gemeente, lgemeente, ...)? |
| Arabic-script consular terms | Arabic | Which spellings of consulate, passport and identity card do people type (القنصلية / القونصلية, جواز / باسبور, البطاقة الوطنية / لاكارط)? |

## 4. Questions of the held-out set to check

The 33 questions in `backend/tests/fixtures/knowledge/darija_holdout.json`
were written by the developer. Please check for each one: is this how a
Darija speaker would ask it, and is the expected service right? Questions
that sound unnatural should be replaced by real phrasings, and the set
should then be extended with questions written by native speakers who have
not seen the corpus, so that the evaluation becomes independent.
