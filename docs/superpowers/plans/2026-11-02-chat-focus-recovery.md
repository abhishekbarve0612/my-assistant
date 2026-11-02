# Chat Focus and Recovery Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans for the interface and a scoped implementer for the recovery service, followed by an independent whole-change review.

**Goal:** Give the chat more usable space and recover failed replies without duplicate user messages.
**Architecture:** Extend existing conversation service/receipts and the shared React conversation. Keep Focus as view state, preserve mounted workflows, and use shared controls and local preference storage.
**Tech Stack:** Python/FastAPI/SQLite; React/TypeScript/CSS; pytest/Vitest.
**Spec:** docs/superpowers/specs/2026-11-02-chat-focus-recovery-design.md

## Global constraints
- Preserve unrelated working changes and reference applications. No paid model calls.
- Reuse Button, Dialog, native select, notice, draft and receipt owners.
- Existing learning/interview/DSA guards and spending admission apply to recovery.

## Review focus
- Ambiguous retry POSTs reuse one identity across refresh.
- Failed or partial replies remain recoverable after history reload.
- Confirmed tool work is not duplicated by recovery.
- Focus and width changes preserve composer, stream and reading location.
- Short/narrow browser viewports expose all controls and the composer.

### Task 1: Server recovery contract
- [x] Write failing service/route tests for retry without duplicate user messages, replay identity, ownership, stale turns, continued partial replies and tool safety.
- [x] Extend conversations service/routes and persisted message metadata; no destructive migration.
- [x] Run focused pytest and lint. Publish the response contract for the UI.

### Task 2: Conversation layout
- [x] Write failing interaction tests for header-free Focus, corner menu, saved width, mounted drafts and navigation collapse.
- [x] Extend WorkspaceShell, WorkspaceView, ConversationView and conversation styles. Keep theme constraints and actual viewport height.
- [x] Run relevant Vitest cases and typecheck; inspect browser at desktop/short/mobile sizes.

### Task 3: Recovery interface
- [x] Write failing interaction tests for failed reply recovery and reload, duplicate prevention and continuation.
- [x] Extend API contracts/client/fake and useTurns with sealed recovery identities; attach actions beside the reply.
- [x] Run conversation/DSA/interview regressions, full frontend suite/build and backend checks.

### Task 4: Review and delivery
- [x] Independently review only this change, resolve material findings, update DESIGN.md and verification evidence.
- [x] Leave changes reviewable on codex/chat-focus-recovery; no push or deployment.


## Execution evidence

Implemented on local branch `codex/chat-focus-recovery`, preserving the unrelated pre-existing maps, Today, shared-style and DESIGN changes. The owner already approved the discussed direction and implementation; no additional approval was requested. No commit, push, live paid call or personal-data write was performed.

Independent recovery review found continuation-intent loss after empty failures and request eviction after long attempt chains. Both have RED→GREEN backend regressions. The integration review found a historical receipt could interrupt a newer stream and spending errors hid recovery after settings correction; both have RED→GREEN frontend regressions. Browser testing found a shrinking viewport could hide the latest reply; a pane-resize regression now pins follow behavior while preserving an older reading position.

Backend: 1326 passed, 2 skipped. Scoped Ruff: clean. Repository-wide Ruff reports 60 existing errors in unchanged modules/tests (including debrief, DSA and jobprep). Frontend: 706 passed across 150 files; production typecheck/build passed. Build retains its existing large-chunk warning.

Browser: isolated fake API at http://127.0.0.1:5179; no browser plugin profile was configured, so the available first-party in-app browser was used. Focus/menu, Full/Wide selection, narrow thread drawer, composer bounds, root overflow, and floating Jump to latest were exercised. At 1280×400 the composer top stayed 311.5px before/after Jump to latest, which computed to absolute positioning. Screenshots live outside the repository in /tmp. No claim is made about paid provider behavior or the owner's native browser chrome.
