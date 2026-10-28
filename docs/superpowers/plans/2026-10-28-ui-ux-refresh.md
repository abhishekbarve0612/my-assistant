# UI/UX refresh implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the existing learning loop easier to navigate, with clear next actions, better layout and purposeful color.

**Architecture:** Extend the current React features and shared tokens. Today owns suggestion reads once and notifies workspace plans after acceptance without remounting editors. LibraryStudio and SourcesView retain their state ownership and expose reveal/state callbacks where needed.

**Tech Stack:** React 18, TypeScript, Vite, Vitest, existing native controls and CSS themes.

**Spec:** ../specs/2026-10-28-ui-ux-refresh-design.md (owner approved with color addition).

## Global constraints

- All changes stay in codex/ui-ux-refresh; leave the main checkout and port 5184 unchanged.
- Preserve all eight presets, Light/Dark/System, stable URLs, draft DOM identity and server state machines.
- Explicit valid workspace selection; no new provider calls or automatic session starts.
- Personal records stay out of learning/workspace context.
- Reuse Button, Icon, Notice, Dialog, drafts and revealed-form focus behavior; controls retain 44px targets.
- No new dependency or font; use the already installed frontend dependencies.

## Review focus

- A suggestion accepted while another minutes form is open must retain that form's exact input and DOM.
- A failed bookmark/suggestion read is not an empty success, including partial workspace failures.
- Sources loading/failure must never trigger a false empty welcome panel; recovered note and upload drafts stay mounted.
- Studio masthead and short phone chat must retain navigation and an in-bounds composer after grouping/wrapping.
- Color categories must retain text/icon meaning and readable contrast in all sixteen preset/mode combinations.

### Task 1: Today next actions and read recovery

**Files:** Modify features/today/TodayView.tsx; add features/today/useTodaySuggestions.ts and TodaySuggestions.tsx if needed; tests in features/today/__tests__/TodayUx.test.tsx. All paths below are relative to web/src unless stated.

**Interfaces:** Consume listActions/getBookmark/transitionAction and existing daily-plan APIs. Produce a Today-owned suggestions state `{items: Action[] | null, error: string | null, reload(): Promise<void>, decide(action: Action, state: "accepted" | "dropped"): Promise<void>, busy: string | null}`. WorkspaceDay receives actionable suggestions and an action refresh signal while preserving mounted local form state.

- [ ] Write regressions for failed/retried suggestions and partial bookmark failures, correct-workspace anchor focus, acceptance not scheduling, and minutes draft identity across suggestion/debrief refresh.
- [ ] Run the focused new tests and confirm failures reflect missing behavior.
- [ ] Implement one suggestions read boundary, explicit retry, partial bookmark recovery, compact empty rows and focused suggestion anchors. Refresh affected plan/action reads on confirmed transitions without auto-replan or version-key remounts.
- [ ] Run new and existing Today/debrief tests; expected all pass. Commit the task.

### Task 2: Navigation, activities and color roles

**Files:** Modify workspaces/WorkspaceShell.tsx, learn/LearnView.tsx, theme/tokens.css, theme/themes.css, styles.css; add a focused ui/learning-experience.css if needed. Modify learn/__tests__/LearnView.test.tsx and workspaces/__tests__/Navigation.test.tsx; extend theme/contrast.test.ts.

**Interfaces:** Preserve ShellData and all routes. Add class/data hooks for grouped nav and category accents; category tokens provide opaque readable ink/surface pairs in light/dark, independent of status tokens. Keep activity selection owned by LearnView.

- [ ] Add behavioral tests for grouped destinations/current-state preservation and a single prerequisite instruction with explicit workspace setup links; extend contrast assertions for actual category pair usage.
- [ ] Run behavioral regressions before implementation; expected failure for missing groups/repeated instructions.
- [ ] Group visible navigation, simplify the activity picker/intro/cards, add labeled icon accents and intentional color surfaces. Preserve Studio masthead structure and explicit selection.
- [ ] Run navigation/activity/appearance tests; expected all pass. Commit the task.

### Task 3: Material entry points with stable editing

**Files:** Modify library/LibraryStudio.tsx, library/LibraryBrowser.tsx, sources/SourcesView.tsx, sources/material.css and shared experience CSS. Add library/__tests__/MaterialEntry.test.tsx; reuse existing editor/source regressions.

**Interfaces:** SourcesView continues owning source reads/writes; optional callbacks expose confirmed source availability and an externally requested reveal without duplicating reads. LibraryBrowser retains the single New note action. LibraryStudio positions existing children without conditionally changing their parent/type.

- [ ] Add regressions for Material's empty entry point, explicit reveal/focus with no upload call, failed/loading sources, global Library's existing source boundary and recovered/open editor identity.
- [ ] Run new tests before implementation; expected failures for missing empty entry/reveal behavior.
- [ ] Promote Add material within workspace Material; keep New note canonical, source drafts/forms mounted, and global Library note-centered with a scoped Material link. Keep reading/editing primary and supporting tools compact.
- [ ] Run Library/source tests; expected all pass. Commit the task.

### Task 4: Workspace/chat layout refinement

**Files:** Modify conversation/conversation-experience.css and shared experience CSS; only add markup hooks to ConversationView.tsx/WorkspaceView.tsx when CSS cannot express the stable title/controls layout.

**Interfaces:** No state/transport change. Existing role, settings, thread visibility, New thread and Focus controls remain mounted with current labels and semantics.

- [ ] Reuse existing Focus, conversation, DSA and regular-interview identity/lock regressions; add a behavioral regression only if a new markup/state change warrants it.
- [ ] Make the title row and wrapping controls stable across intermediate and phone widths; retain canonical viewport/scroll ownership.
- [ ] Run relevant workspace/conversation/session tests; expected all pass. Commit after browser geometry checks confirm the intended layout.

### Task 5: Verify the whole branch and document outcomes

**Files:** Update root DESIGN.md and UX-CONTRACT.md for durable decisions; add docs/review/2026-10-28-ui-ux-refresh-evidence.md.

**Interfaces:** Tokens remain owned by theme/tokens.css, experience layout by shared CSS, preset structure by theme/themes.css. No backend contract changes.

- [ ] Run typecheck, full frontend suite with NODE_OPTIONS=--no-experimental-webstorage and maxWorkers=2, production build and strict premium static audit; expected all pass.
- [ ] Inspect changed workflows in the separate preview: Today acceptance/retry, activity selection, Material reveal/editor recovery and chat Focus/settings. Batch desktop/phone and theme checks; fix functional defects and confirm once.
- [ ] Record actual checks, counts, screenshots and limits. Obtain a fresh whole-branch independent code review; fix important findings with behavioral regressions and rerun the suite.
- [ ] Commit verified changes, retain the isolated branch/worktree and separate preview for the owner. Do not merge, deploy, push or replace the current view.

## Execution record

Native execution in the current session follows the owner's approval to implement the reviewed proposal. No further approval checkpoint is required for the implementation plan; independent whole-branch review remains required before completion.
