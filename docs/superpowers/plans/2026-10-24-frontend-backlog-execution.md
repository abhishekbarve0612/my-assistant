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

### Restored local project after environment switch

Confirmed pushed baseline88b4f06 and recovered the final prior run:535 frontend tests/123files passed and production build passed. Readiness disclosure/recovery changes remain in the working tree. User-created practice code/bin folders were left untouched.

Continued23 with an additive evidence projection: DSA entries and interview scores now carry their exact parent session_id. Owner/workspace filtering is unchanged. The UI checks the one parent session, validates identity/workspace (and terminal interview state), and does not scan histories when the parent ID is returned. Known-parent errors/mismatches have explicit retry; legacy responses retain exact-match bounded scanning. Source-link reads abort on unmount and ignore late responses. No migrations, model calls or automatic mutation retries.

Regression evidence: new backend parent-projection test failed with KeyError before implementation, then passed with all24 debrief/backend route tests. Four new frontend tests cover direct DSA/interview parents, workspace mismatch and explicit read retry; debrief focused25 tests and typecheck pass. Full frontend run and build being verified. The90-day evidence-window constraint remains intentionally unchanged.

Final verification after exact-parent links:539 frontend tests passed across124files;24 backend debrief/route tests passed; TypeScript and production build passed; diff whitespace check clean. No push or owner-data mutation performed. Remaining direct older-evidence/history contract work stays open in23.

### Sustained unfinished-work continuation —25 October

Completed the previously deferred DSA prerequisites (22): guarded owner Skip with expected step/latest event and canonical atomic operation receipts; no skip during running replies or after the final recorded step; receipt-backed notes/code/case-result appends; coordinated interview-to-DSA-tutoring conversion in the existing interview operation transaction. Both lifecycles and the thread role change together, retaining transcript and evidence. Transition is recorded as a back event with explicit transition metadata, avoiding a schema migration. Older servers advertise no capability and retain disabled Skip. Frontend records stable request identities, matches actual receipts on read-back and never automatically repeats these requests.

Two RED conversion regressions corrected: temporary write locks now disable the existing composer without unmounting it; DSA interview actions disable transport replay and reconcile by read. A real browser run started a real-style demo interview, confirmed tutoring, retained an unsent question, and skipped exactly one step. Saved screenshot: screenshots/2026-10-25/dsa-tutoring-after-switch.png. This browser run exposed a StrictMode initial-read cancellation bug; dedicated RED regression added and the abandoned read reference is now cleared on cleanup.

Continued23: exact evidence reads for interview scores, DSA events, review marks and lab runs. The server locates the owner-scoped record's day and reuses established learning/dispute/correction eligibility. This supports citations older than90 days without broad history scans. Network failures remain retryable, unavailable records are never replaced, returned IDs are validated, and older servers use the bounded legacy endpoint. Contract fixtures updated to explicitly represent an older server missing the new route.

Continued30: true cursor pagination for debrief history with stable day/revision boundaries and owner-scoped cursor lookup. Load older reads another server page; failures preserve existing rows and retry the same cursor. Older servers with no cursor are labeled honestly. Tests cover new records inserted between pages and cross-owner cursor rejection.

Last full frontend run:553 tests across127 files passed. TypeScript/build passed. Combined DSA/interview/debrief backend76 tests passed. Follow-up owner-timezone regression reproduced and corrected UTC-based re-solve scheduling and due lookup; final backend verification underway. User practice bin folders remained untouched. No commits/push/deploy/provider calls.

Final results:553 frontend tests/127files passed;77 relevant backend tests passed after the owner-day fix; TypeScript/production build passed; whitespace check clean. Browser demonstrated actual demo interview→tutor→Skip with retained unsent writing. Screenshot evidence saved. Physical phone keyboard/audio, assistive-technology/zoom and broader populated live-data checks remain outside this automated/browser evidence.

### Local UI continuation after the cloud interruption

Recovered the saved 558-test layout checkpoint. Reproduced an uncovered active-DSA phone path that still pushed the composer offscreen. Moved its practice/editor disclosure into the canonical ConversationView height budget, retained mounted notes/chat state, and kept progress/the single countdown in its summary. Fixed horizontal thread-item squeezing, project introduction/card/step spacing, material-search spacing, and Today's empty project-discovery card. DESIGN.md and the browser-validation report describe the observable layout and evidence.

Final verification: **560 frontend tests/128 files passed**, TypeScript/production build passed, strict static premium audit had zero findings, and whitespace check was clean. Source-only independent review found no material regressions. Browser confirmed the DSA composer stays in bounds at 320×640, 375×740 and 1280×900; all eight presets passed collapsed/expanded geometry and unsent-message retention at 375×740. Real catalogue/Today checks were read-only; tutoring and draft interactions used disposable fake data. No commit, push, deployment, paid model call or owner-record mutation was performed. Physical keyboard/audio, screen reader/actual zoom, and exhaustive populated-screen validation remain open.

### Library and expanded-form continuation

Fixed explicit note-writing focus/visibility, cancel and resume focus/draft retention, selected-note reading focus, and missing-version recovery focus. Query-only valid version selection and background refreshes retain their existing focus. Automatic draft restoration does not request keyboard focus. Added two integration regressions and expanded existing paired-writing and revision assertions. Bounded note/material textareas and made guide option labels full 44px touch rows.

Verification: **562 frontend tests/128 files passed**, all 22 Library tests passed after final assertions, final TypeScript/build passed, strict static audit had zero findings and whitespace check was clean. Source-only independent review found no material issues. Browser exercised disposable Library create/edit/cancel/resume at 320/375px and Studio desktop, plus expanded guide/folder/workshop forms. The fake adapter does not serve iframe documents; actual stored-document delivery was not established by the synthetic note. Details and remaining device/accessibility limitations are in the browser-validation report. No owner-data mutation, commit, push, deployment or paid call was performed.

### 26 October — interview and Practice history continuation

Reproduced regular-interview composer overflow on phones, distinct from the DSA route. Integrated interview actions/editors into the shared conversation height budget, retained the visible timer/current question, and added an answer-focused empty state. Tools start folded on phones and short available panes (including Studio's masthead); long questions scroll by keyboard. Lifecycle regressions caught and corrected feedback remount across ending and composer remount during a confirmed tutoring switch. Final feedback refreshes immediately when live state changes; real-interview feedback remains protected.

Manual question entry now has focus/reveal/return behavior, retained Close/reopen values, confirmed approval-state feedback and pending-field locks. Question filters use shared segmented styles. Populated Practice history exposed the same offscreen form issue; a shared useRevealedFormFocus now serves question entry and improved-answer editing, preserves revision drafts, and skips autofocus for initially recovered forms. Updated the deferred DSA panel test to wait for the actual loaded content.

Final verification: **566 frontend tests/128 files passed**, TypeScript/build passed, strict static audit zero findings and whitespace check clean. Independent source review found no further material regressions. Browser verified all eight presets with regular interview tools collapsed/expanded at 375×740, short phone 320×640, Studio desktop 1280×900 with a long question, pause/resume and tutoring-switch draft retention, question entry/save/filter states, and long-answer revision Cancel/reopen retention. Details and remaining physical-device/accessibility/live-model limitations are in the browser-validation report. No owner-data mutation, commit, push, deployment, dependency install or paid call was performed.
