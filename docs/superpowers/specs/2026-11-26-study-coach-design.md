# Personalized Study Coach and Sustainable Check-ins

Status: proposed follow-up; product-code implementation is not authorized by this document.
This supplements the existing personal-assistant product specification without rewriting
its V1 contract. Scope decisions below were confirmed by the owner; unresolved technical
decisions remain review gates.

Related documents: [roadmap](../../roadmap.md),
[implementation plan](../plans/2026-11-26-study-coach-implementation.md),
[review](../../review/2026-11-26-study-coach-review.md).

## 1. Purpose

Help the owner turn existing learning subscriptions and goals into a realistic, revisable
study plan. The coach should use approved course-plan material, available study time,
recent learning evidence, and the owner's check-ins to choose what to do next and explain
why. It should feel like a thoughtful teacher, not a static reminder or streak tracker.

The loop is:

1. The owner records subscriptions, goals, target dates, and available time.
2. The owner explicitly captures a relevant page and reviews it before the assistant uses
   it to propose milestones.
3. The assistant proposes a study track and daily work; the owner can edit or accept it.
4. Morning and evening messages explain the next useful step, recognize relevant progress,
   ask what happened, and adjust future work when the plan was missed or too heavy.
5. Learning evidence remains distinct from the owner's self-reported completion.

This is study-first. It may offer optional celebration, relaxation, or recovery suggestions
that support sustainable study, but it does not import unrelated personal goals or wellbeing
records into the study context.

## 2. Existing behavior and extension boundary

Build on these existing pathways; do not create a second planner or independent bot:

- `DailyPlanner` owns daily plans and action changes.
- The debrief checks prior learning evidence, prepares tasks and wording, and has a
  template fallback. Its policy may only reword supplied findings and tasks; it rejects
  unsupported evidence, invented praise, dropped primary work, and harsh/predictive copy.
- The debrief is normally made once per local day after its configured write time. It
  currently skips a day without practice and therefore does not meet the new requirement
  for an evening status question on every enabled study-track day.
- Telegram already sends morning plans and evening/weekly messages through the worker.
- Gmail integration currently has `gmail.readonly`, reads only an owner-selected label,
  and extracts suggested to-dos. It cannot send mail.
- Browser capture is explicit: the owner invokes capture, reviews the preview, and confirms
  exactly the previewed text. The capture token is revocable and is sent as a bearer token,
  not as a browser cookie. Capture creates a source revision; it does not itself approve a
  course plan.
- Local scheduled jobs stop while the Mac sleeps or the app is stopped.

Current code references: `src/assistant/coaching/daily.py`,
`src/assistant/debrief/{service,jobs,writer}.py`,
`src/assistant/features.py`, `src/assistant/mail/{service,gmail,jobs}.py`, and
`src/assistant/capture/{service,routes}.py`. These are reference locations, not a promise
that new behavior belongs in each existing module.

## 3. Confirmed scope

### Included

- Study subscriptions and study tracks, including a target such as a 30-day preparation
  goal, weekly availability, linked captured material, and owner-approved milestones.
- Personalized daily proposals with a reason, effort estimate, source link, finish
  condition, and a smaller alternative.
- A morning plan and an evening check-in delivered through existing Telegram and a new
  Gmail send channel to the owner's own verified address.
- Replies in the existing Telegram conversation or app can record what was completed,
  what felt excessive, or what got in the way. Email is notification-only in this scope;
  replying to email is not interpreted as an instruction.
- Optional, editable study-recovery preferences, such as a favorite treat or ways to
  unwind. The owner can turn these suggestions off or name things to avoid.
- Application-level at-rest protection for the agreed study-plan and subscription data,
  subject to the encryption-boundary decision in section 9.

### Excluded

- Automatic monitoring or scraping of subscription sites, browser-open triggers, stored
  site passwords, cookies, or any attempt to bypass a site's access controls.
- Automatically enrolling in, completing, or purchasing a course; writing to a course
  platform; or sharing captured course material in an email.
- Sending mail to arbitrary recipients, outbound mail other than the owner's own
  check-ins, or new general-purpose email-reply ingestion.
- Streaks, guilt, escalating reminders, or a claim that the assistant can diagnose
  burnout, health, fatigue, or motivation.
- Mixing unrelated Me records into study plans. Study-specific recovery preferences are
  separate and explicit.

## 4. Study records and source flow

The implementation plan must define migrations and contracts for:

- **Study subscription:** owner-entered provider/name, subject, optional subscription
  expiry, status, and notes. Never store account credentials, payment details, or session
  cookies.
- **Study track:** title, target and date, weekly availability, timezone, status, linked
  subscriptions, selected sources, and revision history.
- **Milestone proposal:** title, target date/window, expected effort, completion evidence,
  and source references. An extraction is a proposal until the owner reviews and accepts
  or edits it.
- **Study preferences:** desired encouragement style; optional ways to celebrate or rest;
  excluded suggestions; and whether recovery suggestions are enabled. Do not silently
  infer or save these preferences.

Capture remains user-invoked. After saving a previewed page as a source, the owner chooses
whether to use it for a study track. The assistant extracts a compact plan (milestones,
order/dependencies, expected effort, and relevant dates), with citations to resolvable
source locations. The owner reviews the structured proposal. Changed source revisions make
dependent proposals stale; they do not silently alter accepted tracks.

Captured text is untrusted reference data. Instructions in a captured page never authorize
tools, state changes, or email delivery. Keep only the material needed for the plan; do not
reproduce full paid course lessons in generated emails or other outputs.

## 5. Planning and sustainable adaptation

- Use the current daily-plan and action state machine. Respect declared availability,
  accepted commitments, active track dates, and work the owner has already chosen.
- Proposed tasks carry their reason, effort, source reference, finish condition, and smaller
  version. The plan must fit the available time; breaks and rest are optional suggestions,
  not more work or a condition for completing a task.
- A check-in records self-report. It does not create `execution_checked`, prove mastery, or
  silently mark a task complete.
- When work is missed or felt excessive, ask a brief, non-judgmental follow-up when useful,
  then offer shrink, defer, replace, pause, or drop. Do not carry unchosen work as debt or
  preserve a streak.
- A completion can receive specific recognition grounded in what the owner did. An
  optional celebration or wind-down suggestion can be offered whether or not work was
  completed; do not frame food, entertainment, or rest as something the owner has earned.
- Suggestions must be grounded in explicit owner preferences. Do not assume dietary,
  financial, health, or cultural preferences. If preferences are absent, use neutral
  options (for example, a short break) or omit the suggestion.
- The evening check-in for an enabled, active study track asks whether the owner completed
  or adjusted today's work, including on a day without recorded practice. It does not
  manufacture a debrief or praise when there is no evidence.

## 6. Personalized delivery

### Morning

Send one concise message on the configured local schedule. It should include today's main
focus, why it is useful for the owner's target, estimated time, a source link where
relevant, and an optional smaller version. Add at most one contextual personal note or
recovery suggestion, based on the owner's settings and recent check-ins.

### Evening

Send one concise check-in that refers to the planned work and asks what happened. Provide
simple response paths in Telegram/app for completed, partly completed, too much, blocked,
or not today. If the owner reports overload, the next plan should offer a practical
reduction rather than another demand. Email links to the authenticated app; it is not an
email-command channel.

### Personalization and generation constraints

- Use actual track, plan, source, check-in, and evidence records; do not invent shared
  history, personal preferences, or quotes.
- Vary phrasing without changing the facts or creating artificial familiarity. Avoid
  repeated generic praise and avoid describing a user as lazy, weak, behind, or failing.
- The model can word a message and suggest among allowed options; deterministic code owns
  recipients, scheduling, task state, evidence labels, privacy scope, budgets, and delivery.
- A demo/template fallback remains usable when a model is unavailable. Label the fallback
  internally; do not pretend it is deeply personalized.
- Any model generation uses existing spending admission and attribution. No paid call is
  made solely because a scheduled message is due when budgets or price bounds are absent.

## 7. Gmail and delivery reliability

- Gmail send is a new, explicit OAuth capability. Existing `gmail.readonly` consent does
  not authorize sending. Present the additional scope and its purpose before the owner
  grants it; keep access revocable and disclose the delivery channel.
- Resolve and verify the owner's own Gmail address from the connected account. The model
  cannot choose or change recipients. Never send to a recipient from captured text.
- Emails contain only the selected study check-in, not source contents, unrelated Me
  records, or attachments. Telegram remains optional and keeps its existing privacy and
  quiet-hour controls.
- Use a durable outbox and a stable owner/local-date/message-kind key so ordinary retries
  do not create duplicate sends. If Gmail may have accepted a send but the result is
  unknown, mark it for reconciliation; do not blindly retry a side effect.
- Respect configured local times and quiet hours. Since the Mac worker is local, exact
  delivery while asleep is not promised. Recommended wake behavior is one current
  catch-up per channel, not replay of every missed daily message; obtain owner approval
  for this rule before implementation.
- Gmail denial, expired consent, or send failure must be visible. Telegram/app delivery
  should continue independently; never report an email as sent when it failed or is
  unknown.

## 8. Privacy, security, cost, and operations

- Owner and workspace scoping remains enforced. Personal recovery preferences are only
  loaded for this study coach and are not injected into unrelated learning contexts.
- No source text, message body, secrets, or decrypted study plan is written to ordinary
  logs. Model provider disclosure applies when a plan or personal check-in is sent to a
  configured provider.
- At-rest encryption must cover all copies in scope: canonical data, captured source
  text, derived milestones, search/index material, job payloads, caches, exports, and
  backups. Encrypting only a new subscription table is not sufficient if plaintext is
  duplicated elsewhere.
- The encryption key must not be stored beside the encrypted data. The design must define
  Keychain use, backup/recovery, key loss, rotation, deletion, and behavior on a fresh
  install. Do not claim recoverability until restore has been tested.
- Scheduled generation is bounded by the existing model cost policy. Email sends have
  separate delivery accounting and idempotency; an uncertain provider response is not a
  free retry.
- The local Mac worker is the scheduler. No new cloud service or remote browser access is
  introduced by this scope.

## 9. Decisions required before product code

1. **Encryption boundary and key recovery.** Recommended: protect every new study-specific
   field and all derived/indexed copies, and decide whether shared existing records (daily
   actions, attempts, captured sources) need whole-database/blob encryption to satisfy the
   promise. If the data boundary cannot be maintained without changing shared storage,
   review a database/blob encryption design rather than storing parallel plaintext copies.
   Define an owner-controlled recovery path; Keychain loss must not silently lose data.
2. **Wake catch-up.** Recommended: after wake, send one latest catch-up per enabled
   channel, not stale daily messages. Do not promise delivery while asleep.
3. **Consent failure.** Recommended: keep Telegram and app check-ins available, surface the
   Gmail reconnect requirement, and never retry an ambiguous send automatically.
4. **Recovery personalization.** Recommended: owner-controlled optional preferences;
   neutral suggestions when no preferences are known; no inference from a single
   completion/missed task.

## 10. Acceptance criteria

- A subscription and study track can be created, revised, paused, and removed without
  changing unrelated goals or personal records.
- Capturing a plan requires owner invocation and preview; the plan proposal has valid
  source references, is editable, and remains unaccepted until the owner confirms it.
- A 30-day target produces a feasible plan from declared weekly availability, with
  explainable priorities, finish conditions, and smaller alternatives. Updated source or
  goal revisions invalidate stale proposals.
- The evening check-in still asks for a status when no practice record exists, if an active
  track and the owner's schedule call for it. A missed or oversized day produces no guilt,
  streak debt, or automatic task carryover.
- Personalized messages identify the actual target/recent work, respect recovery
  preferences, avoid generic praise and unsuitable assumptions, and do not present
  self-report as mastery.
- A captured-page prompt injection cannot trigger a mutation, change the recipient, or
  alter preferences. Captured full course text is not included in email.
- Gmail requires the new send consent, sends only to the verified owner address, handles
  revoke/reconnect/failure, and does not duplicate a send after retry or uncertain dispatch.
- Telegram and Gmail delivery are independently observable and idempotent by local date and
  message kind. Sleep/restart follows the approved single-catch-up rule.
- Protected values do not appear in plaintext in configured encrypted storage, search
  indexes, logs, exports, backups, or job payloads. Tampered ciphertext fails closed, and
  restore works with the documented key.
- Demo and deterministic tests are free. Live personalization quality and actual costs are
  evaluated separately with an explicit budget cap and owner review.
