# Personalized Study Correspondence — Implementation Plan

Revision 2, 27 November 2026. Status: superseded by
`2026-11-27-study-correspondence-implementation.md`; retained as planning history. The
committed Study Coach prototype is not approved against either plan; do not extend, deploy,
or claim it complete until an independent review accepts the current revision and the owner
separately authorizes implementation.

**Goal:** Use a chosen study target, captured resources, and relevant retained learning
signals to write useful daily study correspondence. The coach remains flexible about course
order, responds safely to owner email replies, and stops daily mail when it needs a real
replanning conversation.

**Current foundation:** `DailyPlanner`, coaching actions, learning evidence, daily debrief,
Telegram digests, Gmail read-only mail, browser capture, and the local worker already exist.
Reuse their records and policies; do not make a parallel planner, new bot lifecycle, or new
general email reader. The formal feature contract is in the
[study-coach spec](../specs/2026-11-26-study-coach-design.md).

## Confirmed decisions

- Study-first scope. The selected target is a hard planning boundary; related history may
  affect pace and encouragement but cannot silently add a subject to the plan.
- Subscription details are entered manually; course plans are added through explicit
  browser capture and owner preview/acceptance. No automatic site monitoring or stored
  site credentials/cookies.
- Morning and evening local schedule only; no app-open or study-site-open trigger.
- Send emails to the owner's verified Gmail address. Narrow replies in an
  assistant-generated, verified study thread may update the next proposal. Lasting or
  ambiguous changes to target, deadline, or pace become an owner-confirmed proposal.
- A course platform is a resource inventory, not a rigid curriculum. The coach may propose
  a prerequisite, refresher, or different order inside the selected target and must explain
  why it displaced the platform's next lesson.
- Repeated failed reductions trigger one task-free replanning invitation, then at most four
  weekly low-touch notes before pausing until the owner resumes.
- Application-level at-rest encryption is required for study data. The exact data/key
  boundary remains a pre-implementation decision.
- Scheduled work runs on the local Mac. It cannot run while the machine sleeps.

## Proposed future code areas

These are proposed paths/interfaces, not existing implementation:

- `src/assistant/study_coach/`: subscription and track records, source-to-track links,
  owner-approved milestone proposals, recovery preferences, study-check-in service/routes.
- Existing `src/assistant/coaching/` and `src/assistant/debrief/`: keep action transitions,
  daily plan, attempts/evidence and task selection canonical. Extend inputs or add a
  narrow adapter; do not duplicate action tables or evidence in a parallel study vault.
- Existing `src/assistant/capture/` and `src/assistant/sources/`: keep capture preview and
  source revisions canonical; add an explicit "use for study track" operation.
- Existing `src/assistant/telegram/` and `src/assistant/features.py`: reuse channel
  configuration and local worker schedule. Preserve Telegram behavior unless the owner
  enables the new study track.
- Existing `src/assistant/mail/`: retain the read-only, one-label Gmail integration.
  Add separately consented sending and a thread-matched inbound study-correspondence path;
  do not broaden the model's authority to select recipients, threads, or state changes.
- `web/src/features/`: add study-track management and a recovery preference UI; extend
  Today/debrief for check-in response and explanation. Keep the existing capture preview.
- `tests/`, `evals/`: add fake Gmail delivery, source-plan extraction, sustainability,
  encryption, and schedule/recovery cases. No live Gmail sends or paid model calls in
  default tests.

## Contracts and safeguards to settle in the spec

- `StudyTrack`: owner, title, target date, weekly minutes, status and revision.
- `StudySubscription`: provider/name, topic, optional expiry, status; no login or payment
  secrets.
- `TrackSource`: a specific source ID and revision with provenance and owner confirmation.
- `MilestoneProposal`: proposed order/date/effort/finish condition and resolvable source
  references. Stale input revisions invalidate proposals.
- `RecoveryPreferences`: optional allowed celebration/rest suggestions and explicit
  exclusions; never silently learned from a single check-in.
- `StudyCheckIn`: local date, message kind, plan revision, owner response and resulting
  proposed adjustment. Self-report is not a mastery score.
- `StudyContextSignal`: evidence-backed and fresh scoped facts from sessions, attempts,
  task outcomes, accepted preferences, and self-reports. It is not a free-form dump of
  unrelated conversations.
- `StudyCorrespondence`: stable thread key, protected owner/assistant body, kind, context
  revision, structured reply reading, and pending question/proposal state.
- `StudyEngagementState`: `active`, `replan_needed`, `low_touch_pause`, or `paused`, with
  transition evidence and bounded weekly-contact count.
- `StudyDigestOutbox`: owner, local date, channel, content revision, delivery state,
  provider reference and retry/reconciliation state. Recipient is derived from the
  connected owner's Gmail identity and cannot be supplied by a model.
- Every paid wording pass goes through existing budget admission and attribution. A
  deterministic fallback is allowed when no model is configured or a budget refuses.

The implementation must treat a Gmail response timeout after possible provider acceptance
as an ambiguous side effect. Do not retry blindly; mark for reconciliation. The current
Telegram digest marks delivery before network send to enforce at-most-once behavior; do not
copy that implementation without explicitly surfacing a failed or unknown delivery.

## Work sequence

### Task 1 — Resolve storage, key, and recovery design

Before persisting any new captured plan, map every plaintext copy that would be created:
source revisions, extracted chunks, FTS indexes, model/job payloads, logs, backups, and
exports. Decide whether to use full database/blob encryption or an isolated encrypted vault
with no plaintext secondary index. Define Keychain/key rotation, loss recovery, import,
restore, migration and tamper behavior. Keep the feature disabled until this boundary is
proved. Do not claim that Keychain storage for credentials encrypts the application DB.

**Gate:** owner accepts the encryption boundary and recovery risk. Tests demonstrate that
protected values cannot be read from storage/backup without the key, all required lookups
still work, tampering fails closed, and restore is usable.

### Task 2 — Study tracks and explicit course-plan capture

Add versioned subscriptions/tracks and links to immutable source revisions. Reuse the
existing capture page; require a separate owner action to extract/attach a captured source
to a track. The model proposes resource candidates with citations, course order, and likely
dependencies. Validate source locations and schemas. Owner confirmation is required for
durable milestones, not for every ordinary daily choice within an accepted track.

**Checks:** duplicate capture/retry, deleted or changed source, malformed/hostile page
instructions, invalid references, course plan with no dates, conflicting/overloaded
milestones, a justified prerequisite before the platform's next item, and rejection of
silent target expansion. Verify that capture never imports cookies or changes a
course-platform account.

### Task 3 — Feasible daily planning and humane check-ins

Use the existing planner and action transitions. Select at most the useful work that fits
declared availability; preserve accepted tasks and offer a smaller option. Extend the
study-specific debrief/check-in path to ask for a status every enabled study-track evening,
even when there is no recorded practice. Keep true learning evidence separate from
self-report.

Build a constrained study-context summary from selected track/source records plus scoped
session, attempt, task, and check-in signals. It may adapt difficulty and directness but
must not add a previously unselected topic. Support sustainable, balanced, and intensive
pace modes; after steady success, offer rather than impose a modest increase.

Add optional, user-controlled celebration/rest personalization, grounded in recent
evidence and explicit preferences. Missed/oversized tasks lead to a neutral question and
shrink/defer/replace/pause/drop choices, never automatic debt, guilt, a streak, or a
diagnosis. Do not present food or entertainment as earned only after productivity.

**Checks:** successful task, partial completion, no activity, repeated missed task, task
larger than available time, user asks to rest, no recovery preferences, disabled
suggestions, excluded treat, and changed target. Ensure wording remains evidence-based and
does not reintroduce generic praise rejected by the current debrief policy.

### Task 4 — Gmail correspondence and channel-safe scheduling

Add a distinct Gmail send consent (minimum scope), verified self-recipient, revocation and
reconnect handling. Separately disclose and implement inbound replies only from the verified
owner address that match an assistant-generated opaque thread key and message headers. Strip
quoted text, ignore unmatched or forwarded material, and map a reply to constrained
self-report or proposal data rather than executing model commands. Integrate with the local
scheduler and Telegram morning/evening path, without sending duplicate messages for one
local date and kind. Include a clear preference for channel selection and quiet hours.
Email contains a short personalized summary and authenticated app link, never captured
course text or unrelated personal records.

Implement an outbox with explicit pending/sent/failed/unknown states and observable
delivery status. Model or network errors must not masquerade as success. The recommended
wake behavior is one current catch-up per enabled channel, never replaying a burst of
obsolete messages; obtain owner approval before coding this behavior.

Add `replan_needed`, `low_touch_pause`, and `paused` transitions. Repeated failed
adaptations produce exactly one task-free reset invitation. It stops daily task emails, sends
at most four weekly reconnection notes on no response, then goes silent until explicit
resume. Silence is unknown, never an automatic failed task.

**Checks:** fake Gmail success, revoked consent, permission denied, retry before dispatch,
timeout after possible dispatch, repeated worker tick, local midnight, quiet hours, Mac
sleep/wake, thread forgery, unmatched mail, quote stripping, malformed reply, reset once,
weekly cap, and resume. Confirm only the verified owner address can receive the message.

### Task 5 — UI, evaluation, and release evidence

Add a study-track editor, source/milestone review, editable pace/recovery preferences, and
concise Today/Telegram/email check-in actions. Show the why-now explanation, source link,
current engagement state, delivery status, and a free-form replanning conversation. Do not
expose a source-audit checklist merely to make personalization work.

Create deterministic cases for personalization, plan realism, content-source citations,
no-guilt recovery and safe fallback. Verify account boundaries, at-rest protection,
source deletion, backup/restore, idempotency, cost admission and local worker catch-up.
Human-review live message quality separately with an explicit budget cap and owner
approval. Update operations/setup, backup/restore and release evidence only after the
implementation is accepted.

## Review and execution gates

1. Obtain an independent review of this revision and resolve its findings and the outstanding
   encryption, inbox-scope, and sleep/wake decisions in the feature specification.
2. Do not begin product code until the owner separately authorizes implementation.
3. Before implementation, use CodeGraph for structural questions where indexed; the current
   index omits `src/assistant/mail`, `src/assistant/capture` and `src/assistant/telegram`.
   Targeted reads of those exact files were used for this plan. Do not silently reindex
   unrelated uncommitted work.
4. Preserve all unrelated working-tree changes and original reference checkouts.
5. After implementation, run focused suites first; run the full relevant backend/frontend
   checks and a disposable backup/restore drill before claiming completion.

## Proposed acceptance summary

- Owner-approved course milestones drive feasible, source-linked daily work.
- Morning and evening messages are specific to the current track and yesterday's status;
  they recognize effort, include rest when appropriate, and never rely on a streak. The
  coach may explain why it reordered a platform path.
- Gmail only sends to and reads verified, thread-matched study correspondence for the owner;
  Telegram remains independent.
- Duplicate and ambiguous provider sends are handled honestly and visibly.
- Study data is protected across all persisted/indexed/exported copies within the agreed
  encryption boundary.
- Local sleep pauses the schedule; wake handling follows one explicit catch-up policy.
- Repeated failed adaptation creates a conversation and bounded low-touch pause, not an
  endless daily sequence.
