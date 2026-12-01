# Study correspondence revision review

Date: 27 November 2026. Read-only review of the product design and implementation;
this report does not accept design decisions or authorize implementation.

## Verdict

**Needs architectural revision.** The revised behavior is coherent, but Tasks 2–6
still depend on unresolved storage, reply authorization, and scheduling contracts.
Complete Task 1 before extending the committed prototype.

Reviewed the current study-coach specification, the **27 November** correspondence
implementation plan, the superseded 26 November plan, and the earlier review.
The review brief links to the superseded implementation plan; update that link when
reconciling the package. This review was performed in a separate continuation from
the CLI work, without a second reviewer agent or live-provider validation.

## Required corrections

### 1. Specify one protection boundary compatible with canonical records

- **Location:** specification §§4, 8–9; plan Tasks 1–3.
- **Scenario:** an encrypted correspondence record refers to an ordinary captured
  source and an action whose title reveals the protected study target. The vault
  is encrypted, but source text, derived search entries, or action content remains
  readable in shared storage and backups.
- **Impact:** canonical integration alone does not satisfy the promise to protect
  every copy. Conversely, preserving independent vault plans defeats the explicit
  single-planner requirement. The prototype's service owns source and planning
  data inside its vault; renaming those records is not a migration design.
- **Correction:** record an explicit field/copy inventory and choose shared-storage
  encryption or a precisely narrower protection promise accepted by the owner.
  Define how canonical services read protected fields, handle a locked key store,
  and recover on a fresh install. Include migration of existing vault data,
  rollback, source references, and deletion without losing accepted actions.
- **Validation:** seed distinctive protected values through capture, planning,
  generation, indexing, backup and restore; inspect persistent copies without
  keys; verify authorized reads, tamper rejection, locked-worker behavior, and
  migration retry without duplicate plans or lost history.

### 2. Define the inbound authorization and retention contract before parsing replies

- **Location:** specification §7 and §9.5; plan Task 5.
- **Scenario:** an unrelated or forwarded message reproduces a study subject or
  thread marker. Alternatively, a real reply is fetched by the ordinary mail
  scanner and persisted as extracted suggestions before the study path checks it.
- **Impact:** an opaque key and matching-looking sender string do not by themselves
  define an authenticated reply boundary. The current Gmail port returns a full
  body and lacks the separate metadata-validation interface required by the plan.
- **Correction:** specify account identity binding, accepted sender identities,
  provider thread ID and sent-message/header ancestry, opaque-key storage, and
  treatment of forwards, aliases and ambiguous metadata. Define a metadata-first
  fetch interface and a separate validated body-fetch step. Settle OAuth scopes
  against official provider documentation before coding; distinguish provider-wide
  capability from the application's narrower reading policy. Isolate this path
  from the existing label scanner. Give quoted text, malformed MIME, oversized
  replies, replay IDs and retained bodies explicit handling and retention limits.
- **Validation:** genuine owner reply, forged sender text, copied subject/key,
  forwarded chain, wrong connected account, duplicate message, malformed headers,
  quoted instructions, and unrelated label-selected mail. Rejected messages must
  not reach the model or a study-body store.

### 3. Reconcile explicit changes with confirmation requirements

- **Location:** specification §3 Included versus plan Tasks 4–5.
- **Scenario:** the owner replies, "Move my deadline to 15 December." The spec
  permits an explicitly stated change, while Task 4 requires confirmation for
  target/deadline/default-pace changes. Implementations can reasonably choose
  different behavior from these documents.
- **Impact:** natural correspondence either changes durable direction unexpectedly
  or repeatedly asks the owner to reconfirm an already explicit instruction.
- **Correction:** add a decision table for clear and ambiguous target, deadline,
  default pace, tomorrow-only workload, pause and resume requests. Specify whether
  an authenticated explicit instruction is sufficient confirmation. Tie pending
  proposals to a direction revision and expiry; do not let a late "yes" confirm
  another proposal or overwrite a newer app change.
- **Validation:** explicit date change, ambiguous date, mixed "too much" plus new
  deadline, two outstanding questions, stale confirmation, and concurrent app edit.

### 4. Make engagement transitions and contact caps executable

- **Location:** specification §§5–6; plan Task 6.
- **Scenario:** ten days of silence cause one implementation to send a reset while
  another waits indefinitely because no failed adjustment was reported. A reply
  during a weekly pause may reset the four-week counter even though the owner
  never resumed. Multiple active tracks can each send daily letters.
- **Impact:** the desired quiet pause becomes inconsistent or creates repeated
  contact. Current criteria describe intent without a complete transition policy.
- **Correction:** specify separate inactivity and reported-overload triggers,
  eligibility on non-study days, state-entry timestamps, reset-message identity,
  whether limits apply per owner or track, and which events permit resumption.
  Count weekly contacts durably; unrelated activity must not restart the window.
  Define precedence when a pause arrives while a message is queued.
- **Validation:** silence without failure evidence, repeated overload, sparse
  schedules, multiple tracks, four weekly contacts across restart, late reply,
  explicit pause, and concurrent dispatch. Never convert silence into task failure.

### 5. Pin delivery to current revisions and define uncertainty recovery

- **Location:** specification §7; plan Tasks 1, 5–7.
- **Scenario:** morning text is generated, the owner changes the target or pauses,
  and a queued send dispatches the old text. A worker crashes after Gmail accepts
  a message but before recording its provider reference. A late reply to an old
  letter adjusts tomorrow using an obsolete direction.
- **Impact:** a date/kind uniqueness key prevents ordinary duplicates but cannot
  establish freshness, reconcile an uncertain send, or attribute a late reply.
- **Correction:** specify durable application message identity, direction/plan
  revision, channel/account binding, dispatch claim and lease, pre-send freshness
  checks, and an explicit unknown-send resolution policy. Revalidate before any
  retry and keep old replies attached to their original recommendation. Settle
  one-current-catch-up behavior across quiet hours, date changes and pauses;
  prevent each missed schedule from independently creating catch-up work.
- **Validation:** crash before and after dispatch, unknown outcome, stale pending
  message, target edit during generation, pause before send, late reply, wake
  across both daily windows, and account reconnect. Unknown must never mean sent
  or cause an automatic resend.

## Reasonable trade-offs

- Local scheduling with an explicit sleep/wake limitation.
- Keeping recommendations distinct from accepted actions and self-report distinct
  from learning evidence.
- Template fallback and existing budget admission instead of another model loop.
- Manual source capture and explainable course reordering inside the chosen target.

## Optional future work

Additional providers, course-platform synchronization, cloud scheduling and general
mailbox assistance remain outside this revision.

## Decisions needed for reconciliation

1. The exact encryption promise, shared-storage consequences and migration path.
2. Whether a verified explicit instruction directly changes a lasting setting.
3. The precise inactivity, weekly-contact and wake catch-up policy.

## Evidence and limits

Read README and the original project review brief; inspected prototype
`study_coach/{service,schema,vault,email,delivery}.py` and `mail/{gmail,jobs}.py`.
CodeGraph supplied existing daily-plan contracts but did not return study-coach
or mail internals; targeted native reads covered those gaps without reindexing.
No product code, existing planning documents or user data was changed. No tests,
Gmail access, paid model calls, deployment or external messages were run. Provider
scope/header behavior still requires official-documentation verification during
Task 1 reconciliation; this report does not claim that boundary is validated.
