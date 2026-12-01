# Personalized Study Correspondence and Sustainable Check-ins

Revision 2, 27 November 2026. The owner confirmed the design and authorized implementation
after the independent review. The implementation plan records the storage boundary that
is still open. This supplements the existing personal-assistant product specification.

Related documents: [roadmap](../../roadmap.md),
[implementation plan](../plans/2026-11-27-study-correspondence-implementation.md),
[review](../../review/2026-11-27-study-coach-correspondence-review-brief.md).

## 1. Purpose

Help the owner turn existing learning subscriptions and goals into a realistic, revisable
study plan. The coach should use approved course-plan material, available study time,
recent learning evidence, and the owner's check-ins to choose what to do next and explain
why. It should feel like a thoughtful teacher, not a static reminder or streak tracker.

The loop is:

1. The owner tells the assistant the subjects, target/deadline, resources, available time,
   preferred intensity, and any difficulty with consistency, boredom, or focus.
2. The assistant holds a private, evolving study direction. During setup it may recommend a
   narrower focus, slower start, deliberate variation, or a different pacing pattern; the
   owner corrects the direction when it does not fit.
3. The assistant chooses the next useful daily work from that direction. It does not require
   approval of a detailed syllabus, calendar, or every individual task.
4. Morning and evening messages explain the next useful step, recognize relevant progress,
   ask what happened, and adjust future work when the plan was missed or too heavy.
5. Learning evidence remains distinct from the owner's self-reported completion.

This is study-first. It may offer optional celebration, relaxation, or recovery suggestions
that support sustainable study, but it does not import unrelated personal goals or wellbeing
records into the study context.

The owner chooses a target, deadline, pace (`sustainable`, `balanced`, or `intensive`),
availability, and resources during setup. The target is a planning boundary: history about
Spring Boot cannot silently enter a System Design, HLD, LLD, or DSA direction. The coach can
ask whether an adjacent topic should be included, but only an explicit owner decision
broadens the target. Retained study sessions, attempts, relevant task outcomes,
self-reports, and concise debrief patterns may adapt pacing and tone without a
source-management screen for the owner. They must not introduce an unchosen subject or copy
unrelated conversation text into a new study store or email.

Setup is alignment, not approval of a detailed plan. The assistant may say, for example,
that it will begin with one or two DSA tasks while consistency is fragile, or alternate DSA
with System Design because repetition is becoming boring. It then decides the specific next
work day by day from observed progress and replies. On request it can show a short horizon
or topic range, especially for a deadline, but that overview is directional and not a
binding day-by-day schedule. The owner can correct the focus, urgency, intensity, or style
at any time.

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
- The existing general mail integration uses `gmail.readonly`, reads an owner-selected
  label, and extracts suggested to-dos. Separately, the unreviewed Study Coach prototype
  includes Gmail sending; it does not yet implement verified inbound correspondence.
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

- Study subscriptions and study directions, including a target such as a 30-day preparation
  goal, weekly availability, linked captured material, and assistant-maintained candidate
  topics. The owner sets or corrects the direction rather than approving every daily task.
- Personalized daily proposals with a reason, effort estimate, source link, finish
  condition, and a smaller alternative.
- A morning plan and an evening check-in delivered through existing Telegram and a new
  Gmail send channel to the owner's own verified address.
- Replies in Telegram, the app, or a verified, thread-matched study email can record what
  was completed, what felt excessive, or what got in the way. A clear reply may adjust the
  next proposal's size, ordering, and tone. It cannot silently change the selected target,
  deadline, or default pace unless the owner states that change explicitly; ambiguous
  requests become a focused proposal.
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
  check-ins, or general-purpose email-reply ingestion.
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
- **Curriculum candidate:** title, target window, expected effort, completion evidence,
  source references, and rationale. It is working material for the assistant's evolving
  direction, not a day-by-day commitment awaiting owner approval.
- **Study preferences:** desired encouragement style; optional ways to celebrate or rest;
  excluded suggestions; and whether recovery suggestions are enabled. Do not silently
  infer or save these preferences.

Capture remains user-invoked. After saving a previewed page as a source, the owner chooses
whether to use it for a study track. The assistant extracts a compact resource inventory
(candidate milestones, course order, likely dependencies, expected effort, and relevant
dates), with citations to resolvable source locations. Course order is evidence, not an
instruction: within the selected target the coach may propose a prerequisite, refresher, or
different sequence when it explains why that is more useful than the platform's next item.
The assistant may revise its working candidates as evidence changes. Changed source revisions
make dependent candidates stale; they do not silently alter the owner's target, deadline,
or explicitly chosen intensity.

Captured text is untrusted reference data. Instructions in a captured page never authorize
tools, state changes, or email delivery. Keep only the material needed for the plan; do not
reproduce full paid course lessons in generated emails or other outputs.

## 5. Planning and sustainable adaptation

- Use the current daily-plan and action state machine for explicit owner commitments. Daily
  correspondence recommendations remain assistant-chosen and do not require an acceptance
  tap before they can be sent. Respect declared availability, explicit commitments, active
  target dates, and work the owner has already chosen.
- Proposed tasks carry their reason, effort, source reference, finish condition, and smaller
  version. The plan must fit the available time; breaks and rest are optional suggestions,
  not more work or a condition for completing a task.
- Do not expose a detailed day-by-day curriculum by default. A deadline can inform the
  assistant's private pacing model and a requested brief overview, but does not create a
  fixed calendar the owner must follow.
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
- Encourage sustainable consistency through achievable, meaningful work and recognition
  grounded in recorded activity. Do not display or protect a streak. The assistant may
  gradually adjust daily workload within the owner's chosen intensity and availability.
  Intensive pace means a tightly selected high-value plan, not a long task list.
- If repeated smaller plans still do not land, several reports say `too much` or `blocked`,
  or a reasonable run of planned days has no response or relevant activity, stop optimizing
  privately. Silence is unknown, not failure, and ten days is an outer review window rather
  than a failure counter.

## 6. Personalized delivery

### Morning

Send one concise message on the configured local schedule. It should include today's main
focus, why it is useful for the owner's target, estimated time, a source link where
relevant, and an optional smaller version. Add at most one contextual personal note or
recovery suggestion, based on the owner's settings and recent check-ins.

### Evening

Send one concise check-in that refers to the planned work and asks what happened. Provide
simple response paths in Telegram, the app, or a verified matching email thread for
completed, partly completed, too much, blocked, or not today. If the owner reports overload,
the next plan should offer a practical reduction rather than another demand.

### Reset and pause

When the sustained-adaptation signal in section 5 is met, send one task-free reset letter.
It summarizes what was attempted and adjusted, invites an open discussion about changed
circumstances, deadline, availability, difficulty, travel, illness, or a different target,
and preserves earlier work rather than forcing a new setup. Daily task emails stop while
the track is `replan_needed`. If no response arrives, send at most one warm weekly
reconnection note for four weeks, without a task list or pressure, then transition to
`paused` and send nothing until the owner resumes through the app, Telegram, or a verified
matching email reply. A direct pause request pauses immediately.

### Reply and engagement decisions

An authenticated, unambiguous owner instruction to change a target, deadline, or default
intensity is itself the decision; do not demand a second approval. A temporary request such
as "less tomorrow" changes the next workload only. When intent, date, scope, or authorization
is ambiguous, ask a short question and preserve the existing setting. A clear pause takes
effect immediately; a clear resume restarts only when the owner indicates they want it.
Bind clarifications to the direction revision and question: a late or ambiguous "yes" must
not overwrite a newer change or confirm a different question.

For an initial implementation default, after ten scheduled study days without a verified
reply or relevant recorded activity, send the task-free reset invitation. This is an
inactivity limit, not a claim of missed work. Independently, repeated explicit reports of
overload or blockage after two attempted adjustments can trigger the invitation sooner.
Rest days do not advance the inactivity count. Apply the contact limit across the owner's
study correspondence, not independently per subject. On entering `replan_needed`, cancel
unsent daily messages and send at most one reset invitation, then at most one task-free
reconnection per seven days, up to four, before fully pausing. Persist the count across
restarts. A reply can begin discussion without resuming daily mail; a clear request to
resume or completion of the replanning conversation resumes it. An explicit pause cancels
pending messages and sends no weekly reconnections. Preserve prior study history.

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
- Inbound study correspondence is separately disclosed and limited to the verified owner's
  replies that match an assistant-generated opaque thread key and message headers. Ignore
  unmatched mail, other senders, and forwarded material. Strip quoted earlier messages;
  retain a reply only as protected study correspondence when necessary to preserve the
  exchange. The model returns constrained self-report/proposal data, never commands.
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
- The system builds a constrained study-context summary from selected targets/resources and
  scoped learning records. It may make correspondence feel continuous, but never exports
  full captured pages, unrelated personal records, or secrets into email or logs.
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
5. **Inbound correspondence.** Settle the minimum Gmail scope, opaque thread-key format,
   quote stripping, protected retention, and reconciliation behavior for owner replies.

## 10. Acceptance criteria

- A subscription and study direction can be created, revised, paused, and removed without
  changing unrelated goals or personal records.
- Capturing source material requires owner invocation and preview. The assistant's resource
  candidates have valid source references, but are not a detailed daily schedule requiring
  owner approval.
- A 30-day target informs an adaptive direction based on declared weekly availability, with
  explainable priorities, finish conditions, smaller alternatives, and a reason when it
  chooses a prerequisite or reorders the platform's suggested lesson. Updated source or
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
- A verified thread-matched reply can adapt tomorrow's step but cannot silently broaden the
  target. Repeated failed adaptations produce one reset invitation, then at most four weekly
  low-touch notes before full pause; silence is never recorded as failure.
- Protected values do not appear in plaintext in configured encrypted storage, search
  indexes, logs, exports, backups, or job payloads. Tampered ciphertext fails closed, and
  restore works with the documented key.
- Demo and deterministic tests are free. Live personalization quality and actual costs are
  evaluated separately with an explicit budget cap and owner review.
