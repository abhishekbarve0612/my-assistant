# UI/UX refresh proposal

Date: 28 October 2026. Status: approved by the owner, with an additional request to explore color.
Branch: `codex/ui-ux-refresh`. Base: `7fd9f1504cfb3c6fea35bc7226f5fa6bead48f96`.

## Intent and scope

The owner requested UI/UX work covering navigation, visual style/layout, chat/workspace usability, and the core learning flow. The owner also requires a separate branch and preservation of the current view. This proposal covers all four areas through a coordinated refinement of the existing product. It does not reopen product architecture or add learning features.

The builder's recommended direction is to preserve the eight appearance presets and their light/dark/system modes, while making the daily next action, workspace context and material entry points easier to find. The owner has requested broad coverage; the detailed direction below remains a proposal, not an approved design.

## Evidence and limits

Read README.md, the original independent-review brief, DESIGN.md, UX-CONTRACT.md, the frontend UX backlog and its implementation ledger, and recent browser-validation records. Current source reads covered TodayView, WorkspaceShell, LearnView and LibraryView, plus the relevant library browser. The older review brief describes the preimplementation proposal; README and current source establish that the application now exists.

An isolated in-memory preview at `http://127.0.0.1:5184` was inspected on Today, a populated conversation, Material, the mobile navigation sheet, and Learning activities. The browser viewport was 663 × 827 with the existing Vellum appearance. Existing local demo drafts were observed, retained, and never submitted. This is a preliminary rendered review, not a desktop/phone matrix, live-backend test, or accessibility certification.

CodeGraph tools are unavailable in this session. The original checkout has an index; it was neither rebuilt nor copied. Targeted native reads supplied the context. No original application checkout or personal data was changed.

### Findings that drive this proposal

1. **Today buries a usable suggestion.** Two spacious empty workspace plans precede the suggested task. The text says “Accept a suggestion” without a direct route to it. Current source also converts a failed suggestion read to an empty list, so an outage can look like no suggestions.
2. **Resume conflates unavailable and absent bookmarks.** Failed bookmark reads become null; a plain workspace link then appears under “Pick up where you left off.” A workspace entry is useful, but does not establish a saved resume point.
3. **Navigation presents mixed levels as peers.** Today, Inbox, Library, Learning activities, Interview, DSA practice, Project practice and Me share one uninterrupted list. The activity hub and its specialized destinations compete for attention.
4. **Material's first useful action is secondary.** Search, a semantic-search status and guide creation precede Add material, which sits below the note/library tools. With a recovered note draft, writing correctly takes the main pane; the improvement must retain this priority.
5. **Learning activities repeats a prerequisite.** With no workspace selected, all five cards repeat “Choose a learning workspace above.” The introductory explanation, help disclosure and workspace explanation take substantial room before those inactive choices.
6. **Chat controls are dense at intermediate widths.** Reply role, Thread settings, Threads, New thread and Focus share a crowded toolbar at 663px. The message log and composer were usable in the inspected state. No fresh composer-layout defect is claimed.

## Approaches

| Approach | Benefit | Trade-off |
| --- | --- | --- |
| Visual-only polish | Smallest behavior risk; improves spacing and control alignment | Leaves indirect next actions, repeated prerequisites and hidden read failures |
| Coordinated workflow refinement — recommended | Addresses all four requested areas using existing routes, primitives and contracts | Requires integrated state/navigation checks across several screens |
| Full navigation/theme replacement | Greatest freedom to reinvent the interface | Disrupts existing habits and eight presets; increases regression scope without evidence it is needed |

The recommended approach keeps every existing destination reachable and changes hierarchy and presentation incrementally. It does not merge workflows that have different lifecycle or evidence rules.

## Proposed experience

### Navigation

Use the existing PrimaryNav in both the desktop rail and mobile sheet. Group existing links under **Your day** (Today, Inbox, Me), **Learning** (Library, Learning activities) and **Practice** (Interview, DSA practice, Project practice). Keep the existing Workspaces section and Settings entry. These are visible groups, not new collapsed menus. Preserve route names, direct URLs, Inbox count and aria-current. The active workspace remains visible beyond the first 20 loaded items.

Studio's horizontal masthead must retain its established layout: expose the same destinations and ordering with restrained separators rather than stacking rail headings in the masthead. The mobile sheet must remain scrollable when group labels increase its height. Every destination remains a single navigation action away after opening the sheet.

### Today

Keep active project work and real resume points prominent. Keep all current commitments, personal work, due review, debrief and recovery information reachable. Replace tall empty workspace-plan blocks with compact rows containing the workspace title, time allocation, Change and an Open conversation link. A zero-minute day keeps its neutral language. Nonempty plans retain their full task cards and explicit lifecycle actions.

Empty plans get a **See suggestions** anchor only when a loaded, still-actionable suggestion exists for that workspace. It moves focus to that workspace's first suggestion heading and brings it into view; it never accepts work. Retain full suggestions in one canonical section after the workspace plans. Do not clone action cards into several new panels.

Separate actual saved resume points from plain workspace shortcuts. Failed bookmark reads show a small named retry state without blocking unrelated resume cards. Failed suggestion reads show an inline retry state; confirmed empty results may stay quiet. Loading, empty and failed are distinct.

Use one Today-owned suggestion read/state boundary, shared by the suggestions section and anchor availability. After Accept/Not now, remove the corresponding anchor eligibility immediately. Confirmed acceptance refreshes affected action/plan reads through the existing contracts; it does not automatically re-plan the day or claim the task is scheduled. If it is accepted but not scheduled, keep the existing **Fit into today** behavior and explain that distinction.

Avoid conditional parent relocation and version-key remounts of unrelated controls. Changes to a suggestion must not discard an open minutes edit or another workspace's input. Preserve explicit write/recovery semantics, server plan ordering and personal-versus-learning separation.

### Learning activities

Shorten the introduction to one useful sentence. Put the workspace picker directly under the heading, with its role explained once. Before selection, show one shared instruction and the five activity descriptions without repeating that instruction in each card. Activity destinations appear only with an explicit valid workspace selection. Never infer a workspace from a stale or deleted selection, and do not automatically start a session.

After selection, each card has a concise action label, such as **Open DSA setup**, with an accessible name that identifies its activity. Keep the separate **Open workspace conversation** link. Preserve the canonical workspace query/route for each activity. Help remains optional and does not displace the initial choice. Keep loading, failed, zero-workspace and unavailable-selection recovery states.

### Material and Library

In workspace Material, when confirmed source and note collections are empty and there is no active/recovered editor, lead with **Add material**, **New note**, and a short explanation of what each creates. Global Library stays note-centered: show **New note** and a link to the chosen workspace’s Material for adding sources; retain its existing `showSources=false` boundary. Add material reveals the existing upload/paste form and focuses its first useful control using the established revealed-form behavior; it does not open an OS file picker automatically. Guide creation remains available through its existing disclosure.

When an editor or note reader is active, keep that surface primary and mounted. Put browsing/search tools into a clearly labeled supporting section; do not auto-collapse a form the owner has opened or hide existing source failures as an empty library. Search becomes visually subordinate when there is nothing to search, but remains available; source and note counts may be shown only from confirmed loaded collections.

Retain exact note/review/revision destinations, sandboxed HTML, source ownership and editor save/cancel/focus behavior. Use the same LibraryStudio for global Library and workspace Material. Do not fork the two implementations.

### Conversation and workspace controls

Keep the current conversation, transcript, composer, role selector and shared session-tools slot. Refine the toolbar into a stable title row plus a wrapping controls row. Role, New thread, Thread settings, thread-list visibility and Focus remain accessible; controls may wrap rather than shrink below the existing 44px target. Avoid a new menu implementation merely to fit the toolbar.

Reply-role explanatory text may sit behind its existing settings/help surface where possible; selected role must remain legible. Focus continues restoring the previous navigation/material choices. Opening settings, toggling the thread list, resizing and changing theme must retain composer DOM identity, unsent text, mounted session notes and the existing stream subscription. Regular interviews and DSA must retain their server-owned clock, spoiler rules and write/chat locks.

### Visual system

Use existing tokens, typefaces, semantic colors, buttons, forms, notices, disclosures and dialogs. Improve hierarchy through canonical spacing, consistent heading/body separation, readable card insets and aligned action rows. Do not impose uniform card boxes on presets whose design deliberately uses ruled or open sections. Reserve strong button emphasis for the current primary action in each section.

Owner addition after approval: add restrained color using distinct activity accents and tinted navigation/empty-state surfaces. Keep the primary action tied to each preset's existing primary color. Activity colors label categories, never assessment or success. Define shared light/dark category tokens in tokens.css with readable foreground/surface pairs; preserve existing semantic status tokens. Pair colors with an icon and activity name. No new preset, decorative illustration, raster background, font download or automatic animation. Long labels wrap; long code/tables keep local overflow. Keyboard focus remains visible and not hidden behind sticky UI. Honor reduced motion and forced colors. English remains the UI language.

## Ownership and invariants

| Area | Existing owner to extend |
| --- | --- |
| Navigation, focus-mode shell | WorkspaceShell.tsx / ConversationLayout.tsx |
| Daily plans, suggestions, resume | TodayView.tsx / ResumeCard.tsx / CommissionCard.tsx |
| Activity selection | learn/LearnView.tsx |
| Material and note experience | LibraryStudio.tsx / LibraryBrowser.tsx / MaterialSearch.tsx / SourcesView.tsx |
| Chat and session layout | WorkspaceView.tsx / ConversationView.tsx / shared session-tools slot |
| Visual values and preset structure | theme/tokens.css / styles.css / theme/themes.css |
| Recovery and accessibility | drafts.ts / ui/Form.tsx / ui/Notice.tsx / ui/Dialog.tsx / useRevealedFormFocus.ts |

Resolve exact file ownership against current source during implementation; no replacement API/client/router/state library is proposed. Unknown source states do not authorize automatic network writes. No paid provider, search, LeetCode or external-service action is necessary for this work.

## Verification required before calling implementation complete

- Today: zero/nonzero time, empty/populated plans, multiple workspaces, loading/failing/retrying suggestions and bookmarks, acceptance that is not yet scheduled, Not now, and editing minutes during unrelated updates. Suggestion anchors target the correct workspace and disappear when no longer valid.
- Navigation: every existing route, correct active state/count, more than 20 workspaces including the active one, mobile modal keyboard/Escape/focus return, and Studio masthead.
- Activities: explicit valid workspace, no selection, deleted selection, zero workspaces, list failure/retry; opening an activity causes no start mutation.
- Material: empty/populated, source-load failure, recovered/open draft, Add material reveal/focus, note create/edit/cancel/resume, exact revision navigation, and sandboxed reader retained.
- Conversation: toolbar at intermediate width, long title/labels, Focus enter/exit, tools expanded/collapsed, draft and composer identity across all layout changes; preserve regular-interview and DSA controls and transport locks.
- Render changed surfaces at 320px, 375px, 768px and 1440px widths, plus a short 320 × 640 conversation. Check all eight presets in light/dark for shell/toolbar/Today changes, long text and no unintended horizontal overflow. Exercise keyboard, actual browser zoom where supported, reduced motion and error states. Record unavailable device/assistive-technology checks honestly.
- Run frontend typecheck, appropriate behavioral regressions, the full frontend suite with the established Node webstorage workaround, production build and diff whitespace check. Static UI audit supplements the browser work.

## Isolation and delivery

All tracked edits and review artifacts belong to the isolated `codex/ui-ux-refresh` checkout. Do not switch or edit the original main checkout, restart the original preview, navigate its current browser tab to a replacement, or submit existing demo drafts. Any revised preview uses a separate port and a clearly labeled separate tab after approval. No merge, deployment or publication is implied.

Owner approval was received on 28 October, including the additional color exploration. Write the implementation plan and carry the approved work through verification. Builder discretion covers exact CSS layout, small shared presentational helpers and regression organization within the contracts above. API redesign, automatic workspace choice, renamed routes and new domain features require a revised proposal.

## Independent builder check

A separate read-only reviewer checked this proposal for material unanswered questions before planning and returned **“nothing important left.”** This is a design-completeness check, not approval from the owner, an implementation review, or browser verification of the proposed changes. The initial reviewer attempt failed at model capacity; the retry completed.

Verification at handoff: proposal sections and whitespace checked; no application-file changes against the recorded base; original checkout clean on main. No dependencies installed or runtime tests run for this documentation-only change.
