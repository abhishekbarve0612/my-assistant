# V1 completion implementation plan

> **For agentic workers:** Use superpowers:subagent-driven-development for isolated task ownership and an independent final review. Steps use checkbox syntax for tracking.

**Goal:** Complete the existing V1 user workflows and resolve the owner's accepted application review.

**Architecture:** Keep the Python/SQLite backend, typed React client, established ivory/sage design, owner scopes and explicit action transitions. Reuse existing domain services; add small missing read contracts and a dedicated personal conversation scope where needed. Use additive schema changes only.

**Spec:** `docs/superpowers/specs/2026-10-22-personal-assistant-design.md`, especially §§6, 8–10; review and owner's implementation authorization in this chat.

## Global constraints

- Demo mode by default. No paid-model evaluations, real Calendar connection, publication, or deployment.
- Original applications and personal data remain untouched. Verification uses temporary data.
- Preserve note revisions, immutable blobs, idempotent mutations and stale-write protection.
- Personal content stays separate from learning contexts. Suggestions require explicit acceptance.
- Preserve existing visual identity, keyboard access, error recovery, and 360/768/1280/1440 usability.
- This directory has no Git repository; use the existing workspace, preserve a source snapshot in `/tmp`, and do not invent commit history.

## Review focus

Navigation/reload must recover unfinished writing; a new date/time zone must refresh Today; failed/uncertain operations must retain input without duplicate dispatch; completed and pending reviews must be retrievable; real backend response shapes must match the UI.

## Task 1: Recover writing and correct citations

- [ ] Add failing draft recovery tests for navigation, refresh, distinct threads/notes, failed storage and successful save/send cleanup.
- [ ] Implement one versioned local draft utility and integrate conversation and note editors. Show honest local save/failure state and explicit discard. Keep base revision with drafts.
- [ ] Align note citation kinds with real backend results and add regression coverage.

## Task 2: Complete Today and Practice

- [ ] Add typed activity API module consuming existing goals/actions/plans/attempts/recall/bookmark/reminder routes.
- [ ] Write failing interaction tests for accepting/completing/reducing/deferring/dropping work, zero-minute plans, persisted attempts and recall, and personal-item exclusion in Practice.
- [ ] Implement Today plans, accepted work, recall, reminder catch-up, meaningful resume, and weekly check-in; implement Practice goals/attempts/feedback/repair/recall with accurate evidence labels.
- [ ] Verify real service contracts and no automatic commitments or duplicated plan items.

## Task 3: Complete Me and owner controls

- [ ] Add a personal Mentor entry separate from learning workspaces; persist a dedicated personal workspace/thread with scope enforcement and hide it from learning navigation.
- [ ] Implement personal goals/practices/suggestions, routine toggles, reflections and smaller/rest/stop controls using existing services.
- [ ] Complete reminder preferences, memory inspection/correction/forgetting, export/deletion controls and Calendar refresh feedback in Settings.
- [ ] Add tests for personal separation, input recovery and explicit destructive confirmation.

## Task 4: Recover reviews and material references

- [ ] Add scoped review-list endpoint returning existing/pending reviews for a note and revision; test refresh/restart and inaccessible notes.
- [ ] Restore pending review jobs and completed marks/disputes/acceptance without a new model request, with bounded retry and cancellation.
- [ ] Carry guide/source references from writing beside material into review requests, retaining their revisions.
- [ ] Make material inspection available and collapse add-material forms. Add focused regressions.

## Task 5: Integrate and verify release behavior

- [ ] Independently review the changes and fix concrete findings.
- [ ] Run complete backend/client tests, lint, typecheck/build, demo evaluations and disposable backup drill.
- [ ] Browser-check real-server workflows, draft/review recovery, keyboard, narrow/desktop widths, no-source and zero-time states. Record precise limitations.
- [ ] Update README, DESIGN/UX contract and V1 release evidence; distinguish software/demo readiness from the owner's pending live-model and Calendar acceptance.
