# Feedback audit refinements

Date: 2026-11-09. Local branch: `codex/feedback-audit`.

## Changes

- Reported, thrown and legacy free/local extraction failures no longer create a paid
  reconciliation deadlock. Resume is an explicit user action and preserves prior coverage.
- Paid uncertainty is checked on both start and resume against charge/job history. A paused
  run with a known settled charge can be explicitly retried without erasing that charge.
- A separate reviewer reproduced an in-flight cancellation bypass. The correction includes
  cancelled dispatched calls in the uncertainty guard, with regressions for both new starts
  and resuming another run. Cancellation does not settle unknown paid charges.
- Released undispatched holds are displayed as known zero cost instead of unknown usage.
- Inbox badges include unread audit results. Mark read refreshes the count after confirmation.
  The empty message is suppressed while unread summaries exist or their status is unknown.
  Audit-list failures do not hide ordinary Inbox counts.
- Clear run headings, accessible batch progress, next-run model/free-versus-paid information,
  and a link to model configuration reuse the existing visual system.

## Verification

- Audit, worker, route, general job and budget tests: **59 passed**.
- Full frontend suite: **156 files, 766 tests passed**.
- TypeScript and production build: passed, with the existing large-chunk advisory.
- Changed Python files and tests: Ruff passed. Strict frontend contract audit: zero findings.
- Browser: 1280×800 Settings progress/model labels; Inbox unread count changed from two to
  one after confirmed Mark read; 375×812 Inbox had no horizontal overflow and no captured
  console errors/warnings. Screenshots are `/private/tmp/audit-refined-desktop.png` and
  `/private/tmp/audit-refined-mobile.png`.
- The independent reviewer identified the cancellation issue above and no further material
  UI findings. Corrections were author-verified with regression tests, not claimed as a second
  independent review.

No owner's conversation history was analyzed and no paid model was called. Semantic feedback
quality and instruction usefulness remain unmeasured, pending a separately authorized capped
trial. Existing unrelated changes and lint issues were left untouched. No commit, push or
deployment was performed.
