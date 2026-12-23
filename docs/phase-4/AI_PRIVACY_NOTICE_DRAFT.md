# Privacy notice, AI assistant section: draft for counsel

Date: 2026-12-21. Status: **draft, not reviewed by counsel; not shown to
users.** The text below is written for counsel to correct. It is not
legal advice. It is published to no one until Q-P4 is answered, the DPIA
is updated and the provider (D-08) is chosen ([Phase 4 architecture
report](PHASE4_ARCHITECTURE_REPORT.md) §9).

Placeholders in `{braces}` depend on D-08 and on counsel's answers.
After review, the text is translated into Dutch, French and Arabic. The
French and Arabic versions need a native review (P2-F5). The new version
then gets a new consent version (`AI_ASSISTANT_VERSION` in
`backend/src/marocassist/accounts/profile.py`, now `2026-12-draft`). The
assistant stays off for every user until they accept it.

## Draft text (English)

### The AI assistant

MarocAssist has an optional AI assistant that answers questions about
Moroccan consular procedures. It answers from MarocAssist's own curated
information and shows the official sources it used. **MarocAssist is not
an official source.** Always check the official page before you act.

The assistant is off until you turn it on. You can turn it off at any
time in your settings, and the rest of MarocAssist keeps working.

### What we process

When you use the assistant, we process:

- the questions you type, and earlier questions and answers in the same
  conversation (at most the last three of each);
- the language of the conversation and the consulate in your profile, if
  you chose one;
- technical data about each answer: when it was given, which version of
  our instructions and content was used, which AI model answered, how many
  words (tokens) were used, and which automatic checks the answer passed
  or failed.

Before a question is sent or stored, we automatically remove what looks
like personal data and replace it with a label such as `[e-mail]`:
e-mail addresses, phone numbers, IBAN and card numbers, BSN, passport and
identity card numbers, birth dates and postcodes. This cannot catch
everything. **Do not type names, identity numbers or other personal
details in your questions.** You see a notice when something was
removed.

We do not send your name, e-mail address, account id or other profile
details to the AI service.

### Why, and on what basis

We use your questions only to answer them, to show you your conversation
history, and to keep the service safe and working (for example, to limit
how many questions can be asked per day). The legal basis is your
consent ({counsel: Article 6(1)(a) GDPR; confirm, and say whether Moroccan
law 09-08 applies to users in Morocco}). You can withdraw your consent at
any time. Withdrawing does not affect answers given before.

The assistant does not make decisions about you. Its answers are
information only ({counsel: confirm that Article 22 GDPR does not apply}).

### Who receives your questions

- **The AI service** {provider name, legal entity and address}, which
  processes your redacted questions for us as a processor under a data
  processing agreement. It processes them in the European Union. It does
  not use them to train its models. It keeps them for no more than
  {N, at most 30} days and then deletes them.
- **Our hosting provider** {name}, which stores MarocAssist's database in
  {country}.

Our platform refuses to send a question to an AI service that has not
been recorded as processing in the EU, keeping data for at most 30 days
and not training on it.

{counsel: list sub-processors of the AI service; state the transfer
mechanism if any processing or support access happens outside the EU or
EEA (Q-P4).}

### How long we keep it

- **Conversations** (your redacted questions and the answers shown) are
  kept until you delete them, and deleted automatically 12 months after
  your last message in that conversation.
- **At the AI service:** at most {N} days (see above).
- **Usage records** without the text of questions or answers (time, model,
  tokens, outcome) are kept for {N} days for billing, security and
  abuse prevention. {operator: SaaS-OS attempt retention, default 100
  days; confirm the configured value.}

### Your choices and rights

- Turn the assistant on or off in your settings.
- Rename or delete one conversation, or delete all conversations, on the
  assistant page. A deleted conversation cannot be restored.
- Your data export contains your conversations.
- Deleting your account deletes all conversations.
- You also have the rights described in the rest of this notice (access,
  correction, objection, complaint to the Dutch Data Protection Authority,
  Autoriteit Persoonsgegevens).

## Questions for counsel

1. **Q-P4:** is consent the right basis? Is the data-processing agreement
   with the chosen AI provider enough, and is a transfer mechanism needed
   for its sub-processors or support access?
2. Questions about passports, residence or nationality may reveal
   special-category data (for example religion, or ethnic origin under
   Article 9 GDPR), even after redaction. Do we need to warn about that?
   If so, must the consent be explicit consent under Article 9(2)(a)?
3. The current in-app consent sentence says questions are sent "without
   your name". That is true of the profile, but a user can still type
   their name in a question. Is the sentence acceptable together with the
   warning not to type personal data, or must it change?
4. Is 12 months after last activity an acceptable retention for
   conversations (decision P4-D9)?
5. Which DPIA updates are needed before staging with real users, and
   before production?
6. Does a user in Morocco change any of the above (law 09-08, CNDP)?

## Facts the text relies on (for checking)

| Claim | Where it is enforced |
|---|---|
| Off until consent; withdrawal turns it off | `assistant/consent.py` (`enable_ai`, `disable_ai`, `ensure_ai_on` on every question) |
| Redaction before sending and storing | `assistant/redact.py`, called in `assistant/service.py` before the store and the gateway |
| No name or account ids in prompts | `assistant/prompt.py` sends only evidence, earlier turns and the question; `client_request_id` is a random message id |
| EU, at most 30 days, no training | Tenant preferences set at consent (`ALLOWED_RESIDENCY`, `MAX_RETENTION_DAYS`, `EXCLUDE_TRAINING_USE`); SaaS-OS refuses destinations that do not match what the operator recorded with `ai-provider-data-handling` |
| Last three question and answer pairs | `assistant/prompt.py` `trim_history` (6 turns, 6,000 characters) |
| 12-month retention | `marocassist_assistant_retention` job, `assistant.store.delete_expired` |
| Delete, delete all, export, account deletion | Conversation routes; export section and purge participant (Phase 4 WP C) |
| No question or answer text in SaaS-OS or logs | SaaS-OS attempt rows hold no content; product logs carry ids, status and codes only |
