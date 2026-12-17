# Knowledge base: owner decisions K-D1 to K-D8

Status: **K-D1 to K-D7 accepted by the project owner on 2026-12-09; K-D8
accepted on 2026-12-10.** The decisions were
proposed in the [knowledge base audit](KNOWLEDGE_BASE_AUDIT.md) and the
[implementation plan](KNOWLEDGE_BASE_IMPLEMENTATION_PLAN.md) section 6.
Where another document in this folder still lists one of them as "decision
needed" or as a recommendation, this file is authoritative.

None of these decisions changes an existing architecture decision. ADR-0007
(PostgreSQL full-text search, no embeddings), the Phase 3 decisions P3-D1 to
P3-D12 and the publication gate (CONTENT_GOVERNANCE section 1) stay as they
are. The open blockers P3-D3 (second content reviewer), P3-D10 (editorial
tenant), P2-F7 (branch protection and CODEOWNERS) and Q-K1, Q-K2, Q-K5,
Q-K6 remain open and still block publication of real content.

## K-D1 Private editorial environment

**Decision.** Editorial content is developed in a private editorial
environment outside the public GitHub repository.

**Reason.** The repository is public and stays public until MarocAssist is
finished. A real draft in a commit, branch, pull request or issue is public
at that moment, before any review, rights check or legal answer (finding
K-G1, threat K-T1).

**Consequences.**
- Architecture: none in code. The loader keeps reading `knowledge/`; real
  content reaches that folder only as an approved release (gate G1 to G4).
- Content: drafts, source notes, rights and licence evidence and reviewer
  comments live in the private environment. Rights evidence is referenced
  from `sources.json` by an opaque `rights_evidence_ref`, never stored in
  the public repository.
- Planning: the owner chooses and sets up the environment before the first
  real draft. The editor runbook gets a section on moving an approved
  release from the private environment into a pull request.

**Dependencies.** Owner action (choose the environment, grant access to
editors and reviewers). Before G4 (CODEOWNERS) no real content pull request
is opened at all.

**Revisable.** Yes. It can be relaxed only when the repository becomes
private or when the owner accepts that approved, rights-cleared releases are
public anyway; drafts stay private in either case.

## K-D2 Service codes, document lists and step-by-step procedures

**Decision.** The knowledge model is extended with service codes, document
lists and step-by-step procedures. This needs a separate migration later.

**Reason.** Users look for a service ("passport", "birth registration") and
need a checklist of documents and a sequence of steps. Today items have only
a kind and a free text body. The KB-1 baseline also shows that precision
cannot be measured or improved per service without a service key.

**Consequences.**
- Architecture: closed list of service keys; `service_key` on items;
  structured `requirements` and `steps` per item text; catalogue endpoints
  for services; search filter by service. Additive migration on the global
  knowledge tables (no tenant data, no RLS change); the loader keeps
  replacing content in one transaction.
- Content: every item gets a service key; procedures are written as
  requirements plus steps, in the same structure in every language.
- Planning: work package KB-2. The migration number must be agreed with the
  Phase 4 branch, which plans `0004_assistant` (see K-D6).

**Dependencies.** KB-1 baseline (done); owner approval to start KB-2;
migration numbering agreed with Phase 4.

**Revisable.** Yes, before KB-2 starts. After the migration ships, changes
need a further migration.

**Details accepted on 2026-12-16** (at the start of KB-2; record:
[KB2_SERVICE_MODEL](KB2_SERVICE_MODEL.md)):
- The closed list lives in a reviewed content file, `services.json`, with a
  name per language (Dutch required).
- Every item has exactly one service key; general explanations use
  `general`.
- Keys: the governance list with `divorce_civil_status` widened to
  `civil_status`, plus `kafala` and `general` (13 keys).
- The KB-3 2b topic-key rule is part of KB-2: a published item's topic keys
  must be canonical keys of terms.
- Migration `0005_knowledge_services`; the Phase 4 assistant migration
  becomes `0006` (this replaces the numbering note above). KB-4 then took
  `0006` on 2026-12-17; the Phase 4 assistant migration becomes `0007`.

## K-D3 Darija as a search language

**Decision.** Darija is supported first as a search language, not as a
published answer language.

**Reason.** Darija has no standard spelling and is written in Arabic and in
Latin script; publishing reviewed Darija texts needs native editors and
reviewers that are not available yet. Search support is cheap and already
possible with the term table (`ary` terms).

**Consequences.**
- Architecture: no schema change. `ary` stays a term language; item texts
  stay nl, fr, ar, en. Results are shown in the user's interface language.
- Content: a reviewed Darija term list (target about 150 entries, both
  scripts) mapped to canonical keys.
- Planning: part of KB-3. The KB-1 baseline shows Darija in Arabic script
  as the weakest group (recall@6 0.70).

**Dependencies.** Native-level reviewer for the term list (P2-F5).

**Revisable.** Yes. Revisit after the first real content release; adding
Darija item texts would need a schema change and an owner decision.

## K-D4 Dutch as the primary language for own explanations

**Decision.** Dutch is the primary language for MarocAssist's own
explanations. The original official sources remain leading for official
facts.

**Reason.** One source language keeps translations consistent and
reviewable. Official facts (fees, deadlines, documents, conditions) are
defined by the authorities, often in French or Arabic; a MarocAssist text
can explain them but can never override them.

**Consequences.**
- Architecture: translations record their source language and the hash of
  the source text (KB-5). Facts stay language-neutral values with citations
  to the official source.
- Content: explanations are written and approved in Dutch first; French and
  Arabic versions are translations of the approved Dutch text. Where an
  explanation and the official source disagree, the official source wins
  and the item goes back to review.
- Planning: first release in Dutch, then French and Arabic after
  translation review.

**Dependencies.** K-D5 (translation review); KB-5.

**Revisable.** Yes, per item: an editor may write a text in French first
when the official material is French, with owner approval.

## K-D5 Separate review of translations

**Decision.** Translations need a separate review by a second reviewer.

**Reason.** A translation can change a deadline, condition or amount
without anyone noticing in the source language (threat K-T12).

**Consequences.**
- Architecture: each translated text records its translator and a
  translation approver who differs from the translator; the loader rejects
  a translation whose numbers do not match the referenced facts, whose
  glossary terms are missing, or whose step and document counts differ
  from the source (KB-5).
- Content: a native-level translation reviewer per language (French,
  Arabic).
- Planning: work package KB-5; native reviewers to be found by the owner.

**Dependencies.** People (P2-F5, P3-D3); KB-2 for step and document counts.

**Revisable.** Only to make it stricter. Relaxing it would reopen threat
K-T12.

## K-D6 Knowledge base first

**Decision.** The knowledge base has priority. KB-1 to KB-4 must be
completed before Phase 4 WP E (the answer pipeline) is implemented.

**Reason.** The assistant may only answer from this knowledge base. Building
the answer pipeline on a corpus that does not yet have services, consulate
completeness or measured search quality would hide retrieval problems
behind generated text.

**Consequences.**
- Architecture: no change. Phase 4 WP C (assistant data) and WP D
  (redaction) may continue in parallel; WP E waits.
- Content: none.
- Planning: order KB-1, then KB-2 and KB-3, then KB-4; Phase 4 WP E after
  KB-4. Migration numbers between the `phase-4` branch and the knowledge
  work are agreed before either adds a migration.

**Dependencies.** Owner approval for each work package.

**Revisable.** Yes, by the owner, for example if a later KB package turns
out not to affect the answer pipeline.

## K-D7 Consulate e-mail addresses

**Decision.** Consular e-mail addresses are not shown until they are
verified through a reliable Moroccan official source.

**Reason.** Two of the four addresses on the Dutch government list use
consumer mail domains (Gmail, Hotmail). They may be genuine, but they are
also what an impersonator would use (threat K-T5). The other two have only
a single Dutch source.

**Consequences.**
- Architecture: none required; the existing `contact` attribute with
  status `pending_review` already prevents display as verified. The UI
  shows "not verified, check the official source" instead of an address.
- Content: e-mail addresses are recorded in the private environment with
  status `pending_review` until a Moroccan official source (or written
  confirmation from the consulate, action O-2) confirms them.
- Planning: KB-4 and KB-6 implement the display rule.
- KB-4 detail (2026-12-17): the API removes `email` from a contact value
  unless the attribute is verified; see
  [KB4_CONSULATE_COMPLETENESS](KB4_CONSULATE_COMPLETENESS.md).

**Dependencies.** Owner actions O-1 (read Moroccan sources) and O-2 (ask
the consulates).

**Revisable.** Yes, per address, once verified. The rule itself stays.

## K-D8 Questions with uncertain jurisdiction

**Decision.** When the jurisdiction of a question is uncertain (it names
the municipality and neither Morocco nor a consulate), search keeps showing
weak suggestions together with the uncertainty notice. It never gives a
direct match for such a question.

**Reason.** The suggestions help a user whose question is in fact about a
Moroccan procedure, and the notice plus the absence of a direct match keep
the risk of a wrong answer low. This is the behaviour built in KB-3 part 2.

**Consequences.** None; the current behaviour stays. KB-6 shows the notice
above the suggestions.

**Revisable.** Yes, after the first content release, based on feedback.
