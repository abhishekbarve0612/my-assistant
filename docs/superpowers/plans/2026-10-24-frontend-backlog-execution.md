# Frontend backlog execution

> **For agentic workers:** Use superpowers:executing-plans to implement task-by-task, with regression tests and a fresh final review.

**Goal:** Execute the owner-approved frontend backlog in order while preserving existing source, data, domain contracts and shared UI.

**Architecture:** Extend the existing React client, router, recovery layer and native controls. Backend-provided identities, evidence and transitions stay authoritative. No parallel implementation of chat, workshops, spending or appearance state.

**Tech stack:** React 18, TypeScript, Vite, Vitest/Testing Library; existing FastAPI contracts.

**Spec:** `docs/review/2026-10-24-frontend-ux-backlog.md`, amended by the owner's 24 October instructions below; `DESIGN.md` and `UX-CONTRACT.md`.

## Owner amendments and authorization

- Owner approved starting the list from the beginning, with these adjustments. This authorizes implementation, not deployment, paid runs or external messages.
- Move Appearance out of the long Settings screen. Reuse its rail/topbar shortcut to open a dedicated app-owned picker without navigating away from unfinished work; preserve legacy appearance links.
- Add editor settings and linked-code workflows.
- Defer Telegram linking. Backend intervention remains sufficient at this stage.
- Project practice primarily lets the assistant recommend an existing task or prepare a fresh task when useful. An explicit catalogue/start screen is also approved. Assistant-written tasks should remain reusable when the existing backend catalogue contract supports them; record a backend dependency otherwise rather than claiming persistence or changing the original 45 tasks.

## Global constraints

- Preserve original application checkouts and personal data; use isolated in-memory fixtures.
- Use canonical Field/Button/Dialog/Notice, tokens, router and draft storage.
- No dependency install, paid provider call, commit, push or deployment as an incidental step.
- Source-confirmed backend prerequisites remain gated, including DSA step preconditions and receipts.
- Work in the owner's existing checkout; git metadata is read-only. Track progress here and in the backlog instead of requiring commits/worktree operations.

## Review focus

1. Same-note revision changes, missing revisions and Back/Forward must not show a substituted version.
2. Owner/browser dates can differ; unknown timezone must not silently filter due items as empty.
3. Memory approval may lose its response or change through chat; retain writing and do not replay an uncertain append.
4. Saved reply actions and stop reasons must survive the client state transitions without leaking real-interview assessment.
5. Opening Appearance must retain the underlying conversation/stream/draft and restore keyboard focus on close.

## Execution steps

### Task 1 — exact note revisions (backlog 01)

Files: `features/library/NoteReader.tsx`, `features/library/__tests__/NoteRevisions.test.tsx`, existing router helpers.

- [ ] Reproduce query-only A→B/history navigation, unavailable revisions and manual URL synchronization with consumer-facing tests.
- [ ] Subscribe to `useSearch()`, separate note loading from revision selection, keep exact missing-version recovery, preserve unrelated query/hash parameters.
- [ ] Run revision and library/review regression suites.

### Task 2 — owner-local dates (02)

Files: `features/today/useLocalDate.ts`, Today/Practice consumers and focused tests; existing settings client.

- [ ] Reproduce due filtering/heading across opposite calendar dates and owner-midnight/settings changes.
- [ ] Reuse server owner timezone with explicit loading/error behavior and one shared date implementation; retain calendar-only `addDays()` semantics.
- [ ] Run Today/Practice/timezone suites.

### Task 3 — memory approvals (03)

Files: new focused `api/memoryProposals.ts` and reusable `features/memory/MemoryProposals.tsx`; Inbox, Me and conversation invalidation consumers; transport fixtures/tests.

- [ ] Test Learning/Personal separation, correction, accept/dismiss, refresh, failed and uncertain writes.
- [ ] Integrate the verified routes through existing recovery primitives; no silent approval or private-scope crossover.
- [ ] Run relevant Inbox/Me/conversation suites.

### Task 4 — reply outcomes and limits (04–05)

Files: API message/terminal types, `useTurns.ts`, `ConversationView.tsx`, fake transport and conversation tests.

- [ ] Test saved action summaries after reload and actual terminal limit reasons without automatic continuation.
- [ ] Carry optional returned fields through stream/history state, render plain outcome/status text, and retain real-interview activity suppression.
- [ ] Record any backend persistence gap for limit reasons; do not invent it.

### Task 5 — separate Appearance (owner amendment)

Files: `theme/AppearanceSettings.tsx`, shell/settings integration, appearance/navigation tests, DESIGN/UX contract.

- [ ] Test opening/closing from desktop/phone shortcuts, focus restoration, live theme switch and unchanged unsent chat.
- [ ] Reuse the appearance controls inside the canonical Dialog, remove the large Settings section, preserve legacy deep-link recovery.
- [ ] Run appearance/settings/navigation suites.

### Task 6 — verification and review

- [ ] Run complete frontend suite, typecheck/build and static UI audit where available.
- [ ] Attempt isolated browser preview once; record concrete environment/device blockers without claiming visual validation.
- [ ] Fresh independent review of the actual working diff; reproduce and correct material findings.
- [ ] Update backlog status and handoff with actual evidence.

## Following queue

Continue with Editors (06–07), project practice (08,11–12), material/search/guides and the remaining backlog. Telegram 09 stays deferred. Device validation 10 remains required and runs when an isolated preview/device is available. Larger new surfaces get focused contracts/plans after inspecting their actual backend; this file does not invent those interfaces.

### Task 7 — editor access and folder controls (06–07)

Files: `api/editors.ts`, `features/settings/EditorsSettings.tsx`, `EditorPreferenceForm.tsx`, `features/editors/EditorLink.tsx`, existing chat/DSA/interview/workshop consumers and focused tests.

- [ ] Pair/revoke through `/ide/devices`; one-time codes remain transient, never local-storage credentials. Settings stay in a collapsed disclosure.
- [ ] Save `/ide/settings` through retained raw-input drafts; enforce server bounds, field-associated errors and uncertain read-back.
- [ ] Share one selected watch folder through the verified target contract; show returned state/sharing timing. Pause/resume/end and workshop Check my step are explicit. Pending writes survive remount and are not automatically replayed.
- [ ] Use one canonical linked-folder UI; withhold active interview review feedback; refresh canonical workshops after checks.

### Task 8 — assistant-driven project practice with optional catalogue (08,11–12)

Backend inspection: `PracticeService.find()` already combines the original catalogue and owner-ready assistant drafts; no backend addition is needed to make ready generated tasks selectable again. `module()` alone only includes original catalogue tasks. Use `/practice/tasks` for the combined selectable list and `/practice/drafts` for draft state/module identity.

Files: new focused `api/projectPractice.ts`, `features/projects/*`; router/shell/Practice/Today entry points; export/reuse existing WorkshopDetail; URL selection for exact workshop targets; focused fixtures/tests.

- [ ] `/projects` and `/projects/sessions/{id}` preserve explicit workspace/project/module/filter selection and exact session identity.
- [ ] Read projects/modules/tasks/maps/original files without writes; show scope, reading order, omitted ideas and source labels. Never count original-code viewing as a completed task.
- [ ] Explicit Start retains `{workspace_id, task_id, request_id}` across uncertain responses and retries only after the owner chooses. Handle existing-active-session 409 with its actual session ID.
- [ ] Session page shows copied folder, scope, TASK.md, task chat and canonical workshop/editor controls. End names that the folder is retained. Reads never start a task.
- [ ] Draft requests retain their sealed receipt; bounded read polling shows preparing/ready/rejected/no_model. Ready tasks appear in the same reusable list with Written for you provenance; dropping is deliberate.
- [ ] Assistant-started active sessions are discoverable from Today/related chat; manual catalogue remains an optional entry point, not a new requirement for the assistant's existing tools.

## Progress

- 24 October: amendments captured; baseline `ea67272`, 445 frontend tests previously passed. Task 1 investigating; no implementation claim yet.

### 25 October — implementation checkpoint

Implemented (awaiting final integrated verification): exact note revisions (01); configured timezone/provider and midnight refresh (02); scoped memory proposals with correction/uncertain recovery (03); persisted reply outcomes and limit reasons (04–05, additive backend history projection); editor pairing/settings and shared folder controls (06–07); project catalogue, original-file tours, retained start/stop, draft generation and exact sessions (08,11, part12); active project resume from Today and related conversation; scoped material search, meaning readiness, URL import, guide generation/revision/jobs/recall (13–17); owner reply name and summary note read refresh (18–19); Inbox invalidation after confirmed assistant outcomes (20); grouped Settings and separate Appearance dialog (25 and owner amendment); optional-card failure recovery (part28); phone setup (31); static lab metadata, topic grouping and returned-result copy/comparisons (32–33).

Independent review identified cancelled memory correction retaining hidden text and DSA re-solves not refreshing across configured day changes. Both reproduced and corrected; focused nine-test regression run passed. Earlier complete frontend run passed 473 tests; a fresh full run is underway after the subsequent additions. Settings/summary focused run:82 tests. Material focused run:33 tests. Labs:18 backend and16 frontend tests. Conversation/projects:66 focused tests. Backend terminal-history/DSA run:50 tests. These are incremental evidence, not a claim that all 36 entries are complete.

In progress: remaining practice wishes (12), correction validation/locks (27), note-reading fallback/compact mode (29), fake-mode support for new material routes. Remaining queue: prepared exact destinations (21), DSA preconditions (22), older evidence resolution/backend pagination (23), clearer Learn entry (24), Today hierarchy beyond active-project priority (26), growing list bounds (30), style normalization (34), measured route splitting (35), contextual help (36). Item09 Telegram explicitly deferred. Item10 rendered/browser/phone validation remains open: isolated Vite preview cannot bind a port in this environment (listen EPERM); no rendered/device verification is claimed.

### Final continuation checkpoint

Added practice wishes, exact prepared-exercise selection/source revision projections, Learning activities overview and contextual usage/keyboard help, optional due-recall/summary read failures, correction field locks/errors, note frame fallback/compact mode, large loaded workspace/thread windows, bounded rail navigation, and recoverable Interview/Library/Me/Learn route imports. Today now puts active/resume/plan work ahead of evening/debrief summaries. All original canonical controllers and destinations remain in use.

Fresh independent review reproduced three asynchronous ordering defects: Inbox accepted-card resurrection, old badge reads overwriting current counts, and project draft lists overwriting create/drop outcomes. Added four deterministic deferred-read regressions; invalidate Inbox read generations after confirmed writes, sequence badge reads, and abort old project draft lists before mutation. Inbox/learning focused31 tests and project race/detail5 tests pass after correction.

Verification checkpoint: complete frontend526/117files passed before the four new race tests; backend combined73 passed (preparation, labs, turns, DSA), run from /tmp with demo mode and Telegram disabled to avoid project .env integrations. Final expanded frontend suite underway. Production build passes, entry471.39kB /137.67kB gzip versus537.83kB /154.30kB before route splitting. git diff --check clean. Static premium audit repeated; rendered/phone validation remains explicitly open.

Remaining scope is recorded in the original backlog's implementation-status ledger: deferred Telegram, real device/browser checks, coordinated DSA receipts/lifecycle preconditions, direct older-evidence/history contracts, full populated Today disclosure validation, attempt/history pagination and optional global shortcuts. No permission round or restart of the checklist is needed to continue these when their concrete prerequisites are available.

Final expanded frontend verification completed:530 tests passed across119 files. Production TypeScript/build passed; combined relevant backend73 tests passed; strict static UI audit reported zero findings; diff whitespace check clean. These results include the four asynchronous race regressions. Device/rendered checks and remaining prerequisite-dependent work stay open as listed above.

### Subsequent continuation — browser access restored

Implemented bounded/filterable loaded attempt history with retained previously opened cards; added Settings collapse/expand-all controls preserving drafts/anchors. Two history regressions and one Settings regression added. Real preview now starts, superseding the previous EPERM blocker. In-app browser checks found and fixed narrow-rail Appearance wrapping. Documented actual viewport/theme/draft/keyboard evidence and remaining physical-device limitations in docs/review/2026-10-25-browser-validation.md. Production build passes; final combined frontend run underway after correcting a jsdom closed-details accessibility assertion to check native open state (browser independently confirmed the input hides).

Final verification for this continuation:533 frontend tests passed across121 files; TypeScript/production build passed; diff whitespace check clean. Isolated preview left available at127.0.0.1:5183/settings with compact groups. Viewport override reset and original Desk/System preview appearance restored. Browser report separates measured states from unverified physical-device/live-backend behavior.
