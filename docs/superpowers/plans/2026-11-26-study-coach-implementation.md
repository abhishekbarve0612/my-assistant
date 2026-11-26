# Study Coach and Sustainable Check-ins — Implementation Plan

Status: draft for owner review. This plan covers documentation and a reviewed design only;
feature code is not authorized by the current request.

**Goal:** Add a study-first workflow around subscriptions and owner-captured curricula,
produce feasible daily plans, and send personalized morning/evening study check-ins through
Telegram and Gmail. It must support recovery and rest without guilt or streak pressure.

**Current foundation:** `DailyPlanner`, coaching actions, learning evidence, daily debrief,
Telegram digests, Gmail read-only mail, browser capture, and the local worker already exist.
Reuse their records and policies; do not make a parallel planner, new bot lifecycle, or new
general email reader. The formal feature contract is in the
[study-coach spec](../specs/2026-11-26-study-coach-design.md).

## Confirmed decisions

- Study-first scope. Recovery/celebration suggestions are allowed only as optional
  support for sustainable study; unrelated Me records stay out of context.
- Subscription details are entered manually; course plans are added through explicit
  browser capture and owner preview/acceptance. No automatic site monitoring or stored
  site credentials/cookies.
- Morning and evening local schedule only; no app-open or study-site-open trigger.
- Send emails to the owner's verified Gmail address. Telegram remains available. Email
  responses are not parsed as commands; use Telegram or the app for check-in responses.
- Application-level at-rest encryption is required for study data. The exact data/key
  boundary remains a pre-implementation decision.
- Scheduled work runs on the local Mac. It cannot run while the machine sleeps.

## Proposed future code areas

These are proposed paths/interfaces, not existing implementation:

- `src/assistant/study_coach/`: subscription and track records, source-to-track links,
  owner-approved milestone proposals, recovery preferences, study-check-in service/routes.
- Existing `src/assistant/coaching/` and `src/assistant/debrief/`: keep action transitions,
  daily plan, attempts/evidence and task selection canonical. Extend inputs or add a
  narrow adapter; do not duplicate action tables.
- Existing `src/assistant/capture/` and `src/assistant/sources/`: keep capture preview and
  source revisions canonical; add an explicit "use for study track" operation.
- Existing `src/assistant/telegram/` and `src/assistant/features.py`: reuse channel
  configuration and local worker schedule. Preserve Telegram behavior unless the owner
  enables the new study track.
- Existing `src/assistant/mail/`: retain the read-only, one-label Gmail integration.
  Add a separately consented send capability and a durable digest outbox; do not broaden
  the model's authority to select recipients.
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
to a track. The model proposes milestones with citations; validate source locations and
schemas, and require owner confirmation before using them to shape scheduled work.

**Checks:** duplicate capture/retry, deleted or changed source, malformed/hostile page
instructions, invalid references, course plan with no dates, and conflicting/overloaded
milestones. Verify that capture never imports cookies or changes a course-platform
account.

### Task 3 — Feasible daily planning and humane check-ins

Use the existing planner and action transitions. Select at most the useful work that fits
declared availability; preserve accepted tasks and offer a smaller option. Extend the
study-specific debrief/check-in path to ask for a status every enabled study-track evening,
even when there is no recorded practice. Keep true learning evidence separate from
self-report.

Add optional, user-controlled celebration/rest personalization, grounded in recent
evidence and explicit preferences. Missed/oversized tasks lead to a neutral question and
shrink/defer/replace/pause/drop choices, never automatic debt, guilt, a streak, or a
diagnosis. Do not present food or entertainment as earned only after productivity.

**Checks:** successful task, partial completion, no activity, repeated missed task, task
larger than available time, user asks to rest, no recovery preferences, disabled
suggestions, excluded treat, and changed target. Ensure wording remains evidence-based and
does not reintroduce generic praise rejected by the current debrief policy.

### Task 4 — Gmail send and channel-safe scheduling

Add a distinct Gmail send consent (minimum scope), verified self-recipient, revocation and
reconnect handling. Integrate with the existing local scheduler and Telegram morning /
evening path, without sending duplicate messages for one local date and kind. Include a
clear preference for channel selection and quiet hours. Email contains a short personalized
summary and authenticated app link, never captured course text or unrelated personal
records.

Implement an outbox with explicit pending/sent/failed/unknown states and observable
delivery status. Model or network errors must not masquerade as success. The recommended
wake behavior is one current catch-up per enabled channel, never replaying a burst of
obsolete messages; obtain owner approval before coding this behavior.

**Checks:** fake Gmail success, revoked consent, permission denied, retry before dispatch,
timeout after possible dispatch, repeated worker tick, local midnight, quiet hours, Mac
sleep/wake, and Telegram-only/email-only/both channel settings. Confirm only the verified
owner address can receive the message.

### Task 5 — UI, evaluation, and release evidence

Add a study-track editor, source/milestone review, editable recovery preferences, and
concise Today/Telegram/email check-in actions. The email should deep-link to the app for
response; do not introduce new mail-reply ingestion.

Create deterministic cases for personalization, plan realism, content-source citations,
no-guilt recovery and safe fallback. Verify account boundaries, at-rest protection,
source deletion, backup/restore, idempotency, cost admission and local worker catch-up.
Human-review live message quality separately with an explicit budget cap and owner
approval. Update operations/setup, backup/restore and release evidence only after the
implementation is accepted.

## Review and execution gates

1. Review the design package and resolve the outstanding decisions in the feature spec.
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
  they recognize effort, include rest when appropriate, and never rely on a streak.
- Gmail only sends to the connected owner's verified address; Telegram remains independent.
- Duplicate and ambiguous provider sends are handled honestly and visibly.
- Study data is protected across all persisted/indexed/exported copies within the agreed
  encryption boundary.
- Local sleep pauses the schedule; wake handling follows one explicit catch-up policy.
