# Three-style continuation Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Track results here and in delivery evidence.

**Goal:** Extend the approved Rooms, Companion and Desk presentation through the remaining app.
**Architecture:** Retain shared React routes, domain state, drafts and controls. Add token-based presentation and targeted navigation changes, using the existing home components and the owner's three screenshots as the reference.
**Tech Stack:** React 18, TypeScript, CSS, Vitest, existing in-memory demo API, Playwright.
**Spec:** docs/build/2026-11-17-styles-continuation-review-plan.md (approved by owner in chat).

## Global Constraints

- Frontend only; no backend changes, session recaps or mistakes-to-warm-up work.
- Preserve all three styles, existing visuals and light/dark/system modes.
- Use room tokens; no arbitrary page-local colors.
- Preserve stable routes, mounted conversation/editor state, recovery and explicit work dispatch.
- Use subject/conversation in owner-facing copy; respect reduced motion.
- Work on codex/styles-continuation; preserve unrelated root package-lock.json.

## Review Focus

- Bookmark read failure must not block opening a subject or invent progress.
- Options and Focus must preserve unsent writing and running replies.
- An invalid/deleted subject must never yield a scoped activity link.
- Existing Settings deep links must reveal all containing disclosures.
- Letter badges count letters only; Inbox retains the combined total.

## Tasks

### Task 1: Study and reusable room presentation
**Files:** web/src/ui/RoomHeading.tsx; web/src/theme/styles-pages.css; web/src/features/workspaces/WorkspaceView.tsx; web/src/features/conversation/ConversationView.tsx, DrillBar.tsx; web/src/features/workspaces/NewThreadDialog.tsx; DESIGN.md.
**Interfaces:** RoomHeading takes title, description, room and optional children. Existing headerActions remains ReactNode, now shown in conversation options. Existing getBookmark and getDrill provide all data.
- [x] Add interaction tests for Study bookmark/failure and options draft preservation; watch fail.
- [x] Add subject cards, shared room heading, options dialog and factual drill-position ring.
- [x] Update affected copy assertions; run targeted tests/typecheck and visually inspect three styles.

### Task 2: Notebook and Write continuity
**Files:** NotebookView.tsx, notebooks.css, NotesView.tsx, LibraryView.tsx, WriteView.tsx, letters.css, WorkspaceShell.tsx, InboxView.tsx.
**Interfaces:** useInboxCount exposes letterCount in addition to existing total/refresh. Existing routes remain canonical.
- [x] Test Notebook entry links preserve subject and Write gets letter-only unread count.
- [x] Apply room presentation, field styling, primary New page, secondary notebook management, material/reading entrances, and incoming-letter link.
- [x] Verify Notebook recovery/letters/navigation suites and app-mode colors.

### Task 3: Practice selection
**Files:** LearnView.tsx and its tests; shared room styles.
**Interfaces:** selected activity drives a subject selection dialog; a valid supplied subject builds existing destination URLs without starting work.
- [x] Test card-first selection, scoped links, missing subject and existing map topic/back behavior; watch fail.
- [x] Implement activity-first flow; preserve map and active project continuation.
- [x] Run Practice tests and inspect setup pages for shared visual continuity.

### Task 4: Settings and secondary consistency
**Files:** SettingsView.tsx and its tests; shared page styles/empty state; selected secondary presentation.
**Interfaces:** SettingsGroup accepts initial open state; hash reveal opens every ancestor disclosure. Existing anchors unchanged.
- [x] Test collapsed Advanced and reveal of nested settings anchors; watch fail.
- [x] Reorganize friendly sections; retain spending/data recovery access and apply restrained empty-state visuals.
- [x] Verify Settings/recovery tests, typecheck, full Vitest and production build.

### Task 5: Visual acceptance and delivery
- [x] Compare against supplied screenshots; test all three styles in both modes at 390/1440 plus an intermediate width.
- [x] Exercise menus, Focus/drafts, activity selection, letters and Settings links with demo data.
- [x] Review diff independently, fix findings, and record checks/limitations in delivery evidence.

## Execution ledger

- 2026-11-17: Owner approved continuation direction and order. Supplied exact Today screenshots before implementation.
- Ruling: Reuse the approved visual system directly; no new design-candidate generation. A separate branch isolates changes without a second checkout or dependency duplication.
- Baseline: Existing dependency installation lacks Kalam and several Notebook packages. Restore lockfile dependencies before tests/preview. Original baseline typecheck fails on these missing packages.

- Verification: restored lockfile dependencies; frontend typecheck and production build pass. Full Vitest: 169 files / 806 tests pass. Latest navigation and unread checks: 8 tests pass.
- Browser: 72 captures across six main pages, all styles/modes, 390/1440px. No horizontal overflow or page errors. Additional 768px options/activity and 900px navigation/More checks. All theme switches preserve the Write editor node and draft; reduced motion disables face animation.
- Ruling: the development fake API predates Notebook. Browser empty-index captures use a browser-only NotebookIndex fixture; existing Notebook save/recovery suites validate those mechanics. No backend changes.
- Independent review: fixed subject-query restoration on browser Back and unread-letter accessible description. Both regression tests failed before fixes and pass afterward. Reviewer confirmed no outstanding findings.
- Visual refinement: softened room tint cutoff; compact Desk navigation retains explicit accessible names; options have visible labels.
- Preserved unrelated root package-lock.json. No merge, push, deployment or paid model calls.
