# eval_extra: synthetic KB-1b evaluation fixtures

TEST DATA ONLY. Every item here is fictional and states so in its body.
Nothing here is official consular information, and none of it may be
published to a real knowledge base. The directory is an overlay: tests copy
`../eval/` and add these items, consulates and terms (see
`tests/knowledge_eval_corpus.py`). It is not a loadable content root on its
own, so it cannot be published by mistake with `knowledge check/publish`.

KB-3 part 2 added 16 Darija and Arabic spelling variants and verb forms to
`terms.json` (81 terms). They are not reviewed by a native speaker; see
`docs/knowledge/DARIJA_NATIVE_REVIEW.md`.
