# Feedback audit reliability and usability refinements

Approved scope: improve the existing audit feature, preserving its reviewed on-demand,
incremental, two-bucket, copy-only design. No automatic audit, paid trial, prompt mutation,
new instruction scope, public board, or external notification is introduced.

1. Correct recovery classification. Free/tool-free extraction failures can be retried only
   through an explicit user action, and must not create a paid reconciliation deadlock.
   Unknown paid reservations remain blocked across cancellation and both start/resume.
   Recheck current reservation state when the owner resumes after reconciliation.
   Tests: reported and thrown free failures; paid unknown/cancel/start; known reconciled
   paid retry; cross-run resume gate. Run focused audit, job and budget regressions.
2. Make Inbox delivery consistent. Count unread completed/partial audit summaries in the
   navigation badge. Do not display Nothing waiting while audit summaries are unread.
   Mark-read updates the count after confirmation and never exposes scoped excerpts.
   Audit-list failures must not suppress other Inbox counts. Test empty/unread/read/error.
3. Clarify existing controls. Show readable run state, reviewed-batch progress, current
   next-run model/free-versus-paid status and a real model-settings link. Preserve existing
   components, tokens, keyboard behavior, scope and explicit allowance rules. Test paused,
   completed, in-progress and empty states. No visual redesign or new UI system.
4. Verify changes with focused regression tests, type checking/build and a bounded browser
   desktop/narrow pass. Obtain a fresh read-only implementation review and correct material
   findings. Record results; leave unrelated user changes untouched.

The audit backend is not fully present in the existing CodeGraph results; targeted reads
of the known new module supplement structural lookup. The UI context launcher was unavailable;
existing DESIGN.md, controls and project specifications remain the visual authority.

## Completion

All four steps are complete. Verification and the independent review correction are recorded
in `docs/release/2026-11-09-feedback-audit-refinements.md`. The review's in-flight paid
cancellation scenario was reproduced before correction and now has start/resume regressions.
No new paid reconciliation override or automatic retry was introduced.
