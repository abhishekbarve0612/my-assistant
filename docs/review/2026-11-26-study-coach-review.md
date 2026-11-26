# Study Coach Planning Review

Status: read-only planning review before product-code implementation.
Scope: the [study-coach specification](../superpowers/specs/2026-11-26-study-coach-design.md)
and [implementation plan](../superpowers/plans/2026-11-26-study-coach-implementation.md),
reconciled with the current README, roadmap, setup/debrief evidence, and targeted
implementation references. This is a direct review in the same session, not a second-agent
or live-provider review.

## Verdict

**Needs architectural revision before implementation.** Most of the user-facing workflow
can reuse existing features, but encryption boundaries, Gmail's non-idempotent external
side effect, and missed-schedule behavior need owner decisions and testable contracts before
code is written. The feature must remain an additive, versioned scope; the old V1 spec
explicitly excludes outbound email.

## Findings in descending importance

### Required fixes

1. **At-rest encryption is not yet a contained feature.**

   - **Documents/areas:** [Study coach spec, §§4 and 8-9](../superpowers/specs/2026-11-26-study-coach-design.md);
     existing product spec §4 ADR-03 and §8; implementation reference
     `src/assistant/capture/service.py`.
   - **Failure scenario:** a captured subscription page is encrypted in a new study-track
     table but is also ingested through `SourceService`; source text, chunks, FTS entries,
     job payloads, and backups remain plaintext. The feature claims encryption while copies
     can still be read from the application data directory.
   - **Impact/gap:** capture currently stores exactly the previewed text as a `SourceInput`
     and calls `sources.ingest`; encrypting only the new record is insufficient. The
     existing design uses SQLite metadata, source revisions, search material, and separate
     blobs. The formal spec does not define application-level encryption for all these
     copies.
   - **Correction/validation:** settle whether the feature encrypts the whole DB/blob
     store or creates a vault that prevents plaintext duplicate/index copies. Inventory
     job payloads, derived summaries, exports, backups, logs, search, restore, deletion,
     and model-dispatch staging. Verify no protected value is visible in storage or backup
     without the key, ciphertext tampering fails closed, and restore works with documented
     recovery material.

2. **Gmail send must be treated as a new, uncertain external side effect.**

   - **Documents/areas:** [Study coach spec, §7](../superpowers/specs/2026-11-26-study-coach-design.md);
     existing product spec §1 and §3.7; `src/assistant/mail/gmail.py`,
     `src/assistant/mail/service.py`, and `src/assistant/telegram/digests.py`.
   - **Failure scenario:** Gmail accepts an email, the response is lost, and the worker
     retries. The owner receives duplicate messages. Alternatively, the new sender
     accidentally reuses `gmail.readonly` and reports success although Google rejects it.
   - **Impact/gap:** Gmail's current scope is explicitly `gmail.readonly`; the mail service
     polls a chosen label and stores extracted suggestions, not outgoing messages. There is
     no send outbox. Telegram currently inserts its sent marker before sending, which
     prevents duplicates but can leave a failed message marked as sent.
   - **Correction/validation:** require an explicit `gmail.send` consent, verified
     self-recipient, durable delivery states, and no automatic retry after uncertain
     acceptance. Keep Telegram and Gmail delivery independently observable. Test accepted
     send/timeout/restart/revocation and prove the system never labels unknown or failed
     email as delivered.

3. **The requested evening check-in differs from the current debrief schedule.**

   - **Documents/areas:** [Study coach spec, §§2, 5-6](../superpowers/specs/2026-11-26-study-coach-design.md);
     `src/assistant/debrief/service.py`, `src/assistant/debrief/jobs.py`,
     `src/assistant/telegram/digests.py`, and `src/assistant/features.py`.
   - **Failure scenario:** the owner has an active study track but does no practice that
     day. The current debrief skips days without practice, and the existing Telegram
     evening digest waits for an `evening_summary` with workspaces. No message asks how
     the plan went or whether tomorrow should change.
   - **Impact/gap:** the new goal is a daily two-way follow-through loop, not merely a
     learning-evidence recap. Reusing the current condition unchanged would silently omit
     precisely the difficult days where a compassionate adjustment may help.
   - **Correction/validation:** define a separate study-track check-in eligibility rule
     that can ask for status without inventing evidence or praise. Ensure it is sent once,
     does not duplicate the existing debrief, and offers reduce/defer/replace/pause/drop.
     Test active track/no activity, completed work, partial work, user says "too much", and
     paused track.

4. **Personal warmth needs structured bounds, not a more permissive prompt.**

   - **Documents/areas:** [Study coach spec, §§5-6 and 10](../superpowers/specs/2026-11-26-study-coach-design.md);
     current `src/assistant/debrief/writer.py`.
   - **Failure scenario:** a model repeatedly suggests buying treats, says the owner has
     "earned" rest only after completing tasks, or infers that missed work means laziness
     or burnout. A template fallback remains generic and misses the user's request for a
     personal teacher-like tone.
   - **Impact/gap:** the current debrief carefully constrains evidence and bans generic,
     harsh, and predictive language. It has no explicit allowed recovery preference model.
     Simply relaxing its wording checks risks replacing stale copy with coercive or
     inappropriate personalization.
   - **Correction/validation:** make recovery suggestions optional and owner-controlled;
     provide a neutral fallback; ground recognition in actual events; never make rest or a
     treat conditional on productivity; do not diagnose. Evaluate variations across
     completion, no activity, overload, and explicit "stop/rest" feedback, including
     food-/cost-avoidance preferences.

5. **Sleep/wake behavior and catch-up delivery need a decision.**

   - **Documents/areas:** [Study coach spec, §§7-9](../superpowers/specs/2026-11-26-study-coach-design.md);
     [hosting guide](../operations/hosting.md); `src/assistant/features.py`.
   - **Failure scenario:** the Mac sleeps across both scheduled messages. On wake, either
     nothing arrives or the owner receives stale morning/evening messages in a burst.
   - **Impact/gap:** the local worker is stopped while the Mac sleeps. The user chose
     local-Mac scheduling, so exact-time delivery is impossible in that period. Existing
     morning/evening tasks have separate readiness and once-per-day behavior.
   - **Correction/validation:** owner must approve a single current catch-up or skip rule.
     Test sleep-like missed windows, timezone/day boundaries, retries, quiet hours, and
     simultaneous Telegram/email attempts. Do not promise delivery while asleep.

### Reasonable trade-offs

- **Use the existing model/debrief budget path:** it keeps personalized writing bounded and
  avoids a new agent. A template fallback is reliable but less personal; label this honestly.
- **Keep email one-way in this release:** the user can respond in Telegram or the app. This
  avoids broadening the Gmail read scope or interpreting arbitrary inbound text as commands.
- **Capture only when the owner invokes it:** this is less seamless than background
  monitoring but preserves a review point and avoids handling course credentials/cookies.
- **Maintain local scheduling:** this honors the confirmed deployment choice, at the cost
  of sleep-time delivery guarantees.

### Optional future ideas

- User-requested app-open nudges, richer subscription renewal reminders, or automatic
  platform sync are outside this scope and should be considered only after the manual
  capture-and-plan workflow proves useful.
- A second email provider or messages to other recipients would require a separate consent,
  authorization, and privacy review.

## Three decisions for owner review

1. Confirm the encryption boundary and recovery approach. In particular, decide whether
   shared source revisions/actions must be encrypted with the new study data or whether an
   isolated encrypted vault is feasible without plaintext indexes.
2. Approve one wake behavior: one latest catch-up per channel (recommended) or skip missed
   sends entirely. Replaying all missed messages is not recommended.
3. Approve the Gmail failure policy: an ambiguous send becomes `unknown` and is not
   automatically retried; Telegram/app remain usable while Gmail is reconnected.

## Evidence and limits

- README describes the built app, not the state claimed in the October 2026 draft spec.
  The formal V1 document remains the historical contract and expressly excludes this
  outbound-mail addition.
- CodeGraph is initialized, but its index does not list the existing
  `src/assistant/mail/`, `src/assistant/capture/`, or `src/assistant/telegram/` source
  packages. Targeted native reads of their service, route, job and digest files were used
  instead. The index also reported five pending additions; it was not synchronized, so
  unrelated uncommitted code was not indexed or modified.
- This is a design/documentation review. No live Gmail authorization, external course
  capture, paid model call, deployment, test run, or product-code modification was done.
