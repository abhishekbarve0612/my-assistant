# Chat focus implementation plan

> **For agentic workers:** Use superpowers:executing-plans to implement this approved design inline. Steps use checkbox syntax for tracking.

**Goal:** Give conversations their space back, with optional setup and configuration available on demand.

**Architecture:** Keep conversation and settings content mounted while changing visibility. The shell owns Focus view, the workspace owns thread visibility and creation, and the conversation owns its settings panel. Reuse current role, aim, preference, and editor APIs.

**Tech Stack:** React, TypeScript, existing CSS tokens, Vitest, native dialog.

**Spec:** The owner approved the compact New thread panel, optional session aim, compact role selector, Thread settings, thread-list toggle, and Focus view in this conversation on 2026-10-26.

## Global constraints

- Work in the existing checkout; no commits, dependency installs, paid calls, deployment, or owner-data mutations for testing.
- Keep conversation history, drafts, and running replies intact when hiding panels or navigation.
- Explanation preferences remain workspace defaults and are labelled accordingly.
- Preserve the existing theme system. Focus hides app navigation, workspace tabs, thread list, and side material with an obvious exit.
- Setup is optional, with no mandatory wizard. Configuration remains editable later.

## Review focus

- Optional aim save failure after a successful thread creation must not create duplicates on retry.
- Closing and reopening creation/settings retains unfinished writing.
- Focus and thread collapse preserve the actual conversation node and stream subscription.
- Specialized DSA/interview tools retain their existing controls and role restrictions.
- Focus exits correctly across routing and all structural themes retain a usable layout.

### Task 1: Compact creation

Files: WorkspaceView.tsx, new NewThreadDialog.tsx, ThreadDisclosure.test.tsx.
- [x] Replace the disclosure test with dialog draft-retention, optional setup, and partial-failure retry regressions; observe failures.
- [x] Build a compact dialog using Field/Button/Dialog; guard submissions and reuse a created thread on aim retries.
- [x] Run the focused tests and confirm they pass.

### Task 2: On-demand settings

Files: ConversationView.tsx, FocusPanel.tsx, Dialog.tsx, conversation-experience.css, conversation tests.
- [x] Add regression coverage for hidden setup, settings draft retention, and role changes.
- [x] Add a backwards-compatible open prop to Dialog so settings remain mounted. Replace the role strip with one select and move existing tools inside Thread settings.
- [x] Label explanation preferences as workspace defaults and run affected tests.

### Task 3: Space controls and verification

Files: WorkspaceShell.tsx, WorkspaceView.tsx, DsaConversation.tsx, new ConversationLayout.tsx, styles.css, themes.css, navigation tests.
- [x] Add Focus/thread-toggle regressions proving draft and stream retention and route restoration.
- [x] Wire shell Focus state and workspace header actions without remounting chat; style normal and Focus layouts.
- [x] Verify desktop and phone in the isolated fake preview, including Vellum and structural themes.
- [x] Obtain independent review, resolve important findings, run frontend suite/build/static audit, and record evidence.

## Execution ledger

- Owner's “yes this works, build this” authorizes inline implementation of the accepted design. No additional approval handoff is needed.
- Existing-source implementation uses current tokens and primitives. Hosted design generation is excluded by the existing no-paid-calls/no-installs scope; screenshots and browser validation provide alignment evidence.

- Initial feature regressions: 5/5 failed against the old UI, then passed after implementation. Affected conversation/workspace/DSA-switch run: 69/69 passed.
- Independent review (`ui_layout_review`) found no concrete regressions. Its requested coverage was added for leaving Focus by routing, closing/reopening partial setup, opening a created thread after optional setup fails, and double submission while pending. Focused final run: 7/7 passed.
- Final suite: 129 files, 571 tests passed. TypeScript and production build passed; strict UI static audit reported zero findings; git diff --check clean.
- Isolated browser: Desk/Vellum desktop, Vellum 375×740, Studio 1440×900. Verified optional creation/aim, panel draft retention, Focus exit, and side-material draft retention. No owner records or live model calls used.
- Screenshots: docs/review/screenshots/2026-10-26/chat-normal-vellum.png and chat-focus-vellum.png.
