# Personal companion UI scoped re-review — 30 October 2026

Verdict: **the four original Important findings are addressed in the reviewed fixes**. No additional Critical or Important regression identified in this scoped pass. Browser checks and real fixture/fake parity remain separate implementation evidence; this verdict does not declare C4 or C5 complete.

This was a read-only source review of `personalCoaching.ts`, `HabitExperiments.tsx`, `CommunicationRehearsal.tsx`, and the two new regression test files. Only this review document was added. No production/test files, owner data, or original checkouts were changed; no full suite or paid calls were run. The implementer reported six focused tests and typecheck passing; the reviewer inspected those tests but did not independently rerun them.

## Finding resolution

1. **Check-in response shape — addressed.** `checkHabit` now treats POST success as a check-in result and reads the canonical habit before returning to the card. A transient follow-up read failure leaves the saved report command intact; retry uses its original outcome, note, expected revision and request ID. The regression directly supplies the backend's check-in-shaped POST response and verifies the returned habit has the saved history.

2. **Controls during a running counterpart reply — addressed for the reported failure.** New explicit controls read the current rehearsal revision before mutation. Turn-state notifications now refresh on both acceptance and completion, while retries retain their recorded revision and request ID. The three held-reply tests verify pause, end and finish send the accepted turn revision without waiting for completion. Those tests stub the conversation child and do not independently prove browser/provider cancellation; retain the planned integration/browser checks for that boundary.

3. **Stale recovered edit lock — addressed.** Recovered drafts are compared with the current base revision. A visible, explicit rebase action preserves the owner's edits; definitive mutation rejections release the pending lock without clearing text. Reload updates the editing base, and Cancel change is available when a request is not running. The recovery regression verifies preserved text and explicit rebase before saving. Ambiguous failures continue to retain the original immutable pending proposal.

4. **Discarding uncertain IDs after failed reload — addressed.** Habit and rehearsal reload actions no longer clear pending mutations. Pending card commands survive remount and are replayed unchanged; definitive mutation rejection, or confirmed mutation success, resolves the lock. The regression verifies lost-response/failed-reload/remount retries share one request ID. It does not rely on a successful list read being proof of the earlier mutation's outcome.

The fixes remain within the existing Me/Talk surfaces and preserve the established composer, thread draft keys, explicit acceptance and reminder opt-in. No theme or redesign changes were introduced by the reviewed correction round.
