# Frontend, UI, UX and design backlog

Reviewed: 24 October 2026. Source baseline: `ea67272`. Scope: the checked-out My Assistant web application, current backend contracts, frontend handoffs, design contract and release evidence.

This is an assessment and recommended work order. It does not authorize or begin feature implementation. No application source, original reference checkout, personal data, provider configuration or remote was changed for this review.

## Main assessment

The application already has a substantial frontend. Its biggest remaining need is to expose recently added backend capabilities and make the existing workflows easier to find and trust. A replacement visual identity is not the first priority.

Start with citation/date correctness, memory approval and reply outcome visibility. Then connect editor access, project practice and Telegram. Complete browser/device verification alongside those changes. Improve navigation and screen density after the missing workflows are visible, so the new structure reflects the actual product.

No P0 application-wide blocker was established. P1 means a correctness issue or an important missing workflow; it does not mean every entry is a critical defect. P2 improves a usable workflow or exposes a smaller capability. P3 is enhancement/polish. Order within each group is my recommendation, not an already approved implementation sequence.

Status labels:

- **Confirmed gap:** the inspected backend supports it, but the client has no corresponding integration or drops its returned data.
- **Source finding:** the current client logic establishes a concrete failure scenario; it has not been reproduced in a running browser here.
- **Recommendation:** an improvement inferred from the current product, not a missing contractual requirement.
- **Backend dependency:** frontend work alone cannot safely complete it.
- **Verification gap:** implementation exists, but evidence does not establish the claimed experience.

Effort is relative: S = a bounded control/adapter change; M = a workflow across components; L = multiple connected surfaces. These are scope comparisons, not delivery estimates.

## What already exists — preserve it

| Area | Present in current source |
| --- | --- |
| Application foundation | Login/offline boot, onboarding, stable route helpers, workspace navigation, mobile navigation sheet, visible demo mode. |
| Conversation | One canonical stream, stop/reconnect, preserved drafts and unconfirmed send identity, Markdown, code copying, IME protection, local/browser dictation and read-aloud. |
| Settings | Model selection, availability/pricing, voice, delivery preferences, spending/cost history, source folders, push, Calendar, Gmail, capture and memory/data controls. |
| Appearance | Eight DIY Projects presets, independent Light/Dark/System, startup restoration, cross-tab sync and structural theme differences. Adding dark mode or rebuilding these presets is not outstanding work. |
| Learning | Source upload/paste/inspection, nested library, note editing/versions/review/disputes, practice attempts, recall, misconceptions, workshops, decision journal and session focus controls. |
| DSA | Problem opening/fallbacks, setup, canonical thread panel, notes/code/cases, interview states, recap/history and Today revisit. It is implemented, subject to the dependencies below. |
| Debrief | Today card, feedback/corrections, evidence sheet, preferences, history and task acceptance. The earlier generic “auditor” is this Daily debrief feature. |
| Labs and evidence | Lab inputs/presets/predictions/results/history, stored-run destinations and exact original note-review/mark links. These earlier handoff gaps have already been closed. |
| Personal side | About me, personal goals/practices, reflections, routines, to-dos, weekly check-in and look-backs. |

Evidence: `web/src/router.ts`, `web/src/features/workspaces/WorkspaceShell.tsx`, `DESIGN.md`, `UX-CONTRACT.md`, and the current feature directories. Older release documents sometimes still say Codex must build a feature that now exists; current source and the later completion handoffs take precedence for implementation status.

## P1 — correctness and important missing workflows

| ID | Work | Status / effort | Why it comes first | Completion check |
| --- | --- | --- | --- | --- |
| 01 | Make note revision citations reactive and exact | Source finding · M | `NoteReader.tsx:34–41` reads `revision` only while loading the note. Changing only the query for the same note does not reload/select it. An unknown requested revision also silently selects the current revision. A citation can therefore display a different version from the one requested. | Opening revision A, then B of the same note, Back/Forward and a missing revision must select the exact requested version or show a named unavailable state. Manual version selection should update the URL. Keep the existing exact review/mark selection. |
| 02 | Use the configured owner timezone consistently | Source finding · M | `PracticeView.tsx:51` compares recall dates with browser-local `localDate()`. Today’s heading/midnight refresh also uses browser time, while the backend and debrief use owner settings. A travelling device can hide a due item or label the wrong day. | Test a browser and owner zone on opposite calendar dates, owner midnight and a timezone settings change. Due recall, Today labels and refresh agree with the configured zone/server dates. Preserve the cost report’s already correct date handling. |
| 03 | Add memory-proposal approval and correction | Confirmed gap · M | Backend `/memory-proposals` supports list/accept/dismiss, but Inbox and memory controls only cover profile proposals, actions and already remembered facts. An important consent step is reachable through chat/API only. | Show Learning proposals in their proper context, Personal proposals in Me, editable text, Accept/Not now, busy/error/uncertain states and provenance. Refresh after a completed chat action. Never silently accept or mix personal proposals into Learning. |
| 04 | Preserve and display what a reply changed | Confirmed gap · M | Backend messages include `actions`; frontend `Message`/`ChatItem` omit them and `fromMessage()` initializes empty activity. After reload, the owner loses the visible record of reminders/proposals/notes created by a reply. | Render the backend’s saved action summaries beneath the correct reply, retain them after reload, and refresh affected views. Use typed destinations only where returned; do not parse arbitrary prose into guessed IDs. Existing live activity remains separate from confirmed outcomes. |
| 05 | Explain replies that stopped at a limit | Confirmed gap · S | Backend terminal events carry `limited_by`; `stream.ts` and `useTurns.applyEvent()` discard it. A cut-short answer looks complete. | Display neutral step/tool/time/budget/length labels for the actual returned reason. Do not resend or continue automatically. If the reason must survive history reload, agree its persisted projection with the backend. |
| 06 | Settings → Editors: pairing, devices and data controls | Confirmed gap · L | `/ide/devices` and `/ide/settings` exist, but the web client has no IDE API module, section or pairing surface. The extension’s side panel does not replace web pairing/settings. | Show one-time pairing code/expiry, copy status, refresh, paired/last-used device list, unpair consequences, install instructions, nudge timing/caps, excludes and retention. Explain what files are shared before enabling access; retain drafts on failed saves. |
| 07 | Connect editor folders to chat, DSA, interviews and workshops | Confirmed gap · L | IDE link/watch/state/check routes exist; those web surfaces do not expose them. This also blocks the intended project-task experience. | Shared linked-folder component shows read-only scope, editor, sharing timing, last sync and paused/ended state. Add Pause/Resume/Unlink, target-specific editor chat, watched-folder setup for Zed/IntelliJ and deliberate Check my step. Show planned step files and returned line feedback. Review results must retain the distinction between reading code and running it. |
| 08 | Build the project-practice browse/start/resume loop | Confirmed gap · L | Backend `/practice` supplies projects, modules, catalogue tasks, sessions and watched practice folders. Existing `features/practice/PracticeView.tsx` is recall/attempt practice, not this feature. There is no project catalogue or project-session UI. | Browse Bazaar/CityPass → module → task; filter build/refactor/extend; select a learning workspace; start once with retained request identity; show folder/scope/TASK.md/first reading; reuse the workshop and editor link; resume active task; handle 409 by opening its actual session; stop with “folder stays” copy and show history. Depends on 07 for the complete check/review loop. |
| 09 | Add Telegram linking and connection status | Confirmed gap · M | `/telegram`, `/telegram/link-code` and `/telegram/unlink` exist, but Settings has no connection section. Debrief already exposes a Telegram inclusion checkbox without a way to link Telegram there. | Show configured/unconfigured/linked states, expiring `/start` text with Copy, refresh after linking, and Unlink. Explain morning plan, evening summary, debrief inclusion and host availability. An unconfigured bot gets setup guidance rather than a working-looking Link button. |
| 10 | Verify current screens in real desktop/mobile browsers | Verification gap · L | New structural presets, DSA, debrief, labs and note-review continuation have no current browser/device evidence. Existing screenshots predate parts of this work. | Capture current desktop and 320/375/414/768px states; inspect every preset for overflow and representative light/dark states. Check open menus/selects/dialogs, long content, 200% zoom, keyboard/focus, reduced motion, phone virtual keyboard, draft recovery and audio permissions/playback. Record actual device/browser and results. Tests/build alone cannot close this entry. |

Primary evidence for 03–09: `docs/build/2026-10-23-agent-quality-frontend-handoff.md` §§1–15; verified route source in `continuity/routes.py`, `conversations/service.py`, `telegram/routes.py`, `ide/routes.py`, `practice/routes.py`; current frontend contracts, settings, shell, inbox and conversation controller. IDE/project routes were read directly because the existing CodeGraph index does not cover those newer modules.

## P2 — expose capabilities and reduce daily friction

| ID | Work | Status / effort | Specific scope and completion check |
| --- | --- | --- | --- |
| 11 | Assistant-written project tasks | Confirmed gap · M | Add “Write me a task for this” on a module, retained ask/workspace/request ID, bounded reads for preparing, ready/start/drop, rejected/problem/explicit new retry and no-model recovery. Label `written_by: assistant` as “Written for you”; show the `original_is_answer: false` caveat. Do this after the catalogue/session loop, not as a separate practice system. |
| 12 | Project code tours and practice wishes | Confirmed gap · M | Use project/module maps for collapsible “How it fits together”; read original files in order with file names/line numbers; show “Left out on purpose”. Add wishes with open/done/dropped states and returned closest-task links. Original codebases stay read-only. |
| 13 | Search material from the interface | Confirmed gap · M | The workspace search API exists; there is no direct Library/Material search control. Add workspace-scoped search with titled excerpts and exact source/note revision/location destinations. Include clear, empty/no-results/error, IME-safe request timing and stale-response cancellation. A global search across workspaces would need a separate backend contract; do not imply it already exists. |
| 14 | Show search-by-meaning readiness | Confirmed gap · S | Surface `/search/meaning` model/indexed/pending quietly near material search or source settings. Distinguish off, indexing, ready and failed read; do not label all search results “semantic” or confuse this with chat-model availability. |
| 15 | Add a public URL directly as material | Confirmed gap · M | `POST /workspaces/{id}/sources/url` exists; Sources currently offers upload/paste/folders only. Add a URL option with retained input/receipt, source-list refresh and named refusal/fetch errors. Preserve capture/paste as deliberate fallback. |
| 16 | Create/revise study guides and follow their jobs | Confirmed gap · L | The API supports prompt, research, no-rush and revision inputs; the client has a reader but no direct guide request flow. Add a bounded request form and recoverable job card: queued/writing/succeeded/failed/cancelled/reconciliation, explicit cancellation where supported, then Open guide. Explain multi-section generation may take minutes without inventing percent complete. A general historical jobs centre needs a list endpoint; current API retrieves jobs by known ID. |
| 17 | Connect finished guides to their recall proposals | Recommendation backed by contract · M | Show questions linked by the guide’s origin/revision or returned recall job ID; reuse existing Accept/Not now controls. Existing Practice recall works and should remain canonical. A new guide’s late completion should become discoverable without an owner guessing to reload Library. |
| 18 | Let the owner set the name used in replies | Confirmed gap · S | Backend settings accepts `name` up to 40 characters; `DeliverySettings` and Settings omit it. Add a labeled field with clear-to-empty behavior, actual saved state and standard failed/uncertain-save handling. Avoid duplicating name in an unrelated profile field. |
| 19 | Display the backend’s evening and weekly summary notes | Confirmed gap · S | Both responses support `note`; `EveningSummaryCard` and `WeeklyCheckIn` omit it. Show returned prose above the structured record, allow null, and support explicit/bounded read refresh for a note arriving later. Keep Daily debrief distinct from these summaries. |
| 20 | Refresh Inbox counts and suggestions after relevant changes | Source finding / recommendation · M | `useInboxCount()` loads on shell mount and explicit Inbox callbacks. A newly created/accepted suggestion in chat can leave the badge stale. Introduce targeted invalidation after confirmed actions and visibility return; keep personal scope correct. Failure should retain last-known data with retry rather than implying zero waiting items. |
| 21 | Open the exact prepared item | Source finding · M | `PreparedCards.tsx:39` links to generic Practice/Material regardless of the ready result’s identity. Resolve exact exercise/source/note destinations from actual returned metadata, reuse destination helpers and show unavailable evidence honestly. If identity is missing, request an additive backend projection. Opening a card must not generate new work. |
| 22 | Close DSA backend prerequisites, then enable the controls | Backend dependency · L | Skip is intentionally disabled pending expected-step/revision validation. Conversion to tutoring needs a coordinated DSA/interview lifecycle. Append writes need server receipts/revisions, and persisted message serialization needs `ordinal` for exact flag placement. Keep the existing recovery locks and unanchored-feedback fallback until contracts land. Validate two-device stale writes, lost responses, pause/expiry and spoiler withholding before enabling. |
| 23 | Resolve older evidence without scanning histories | Backend dependency · M | Debrief DSA-event/interview-score links inspect bounded candidate histories; debrief history is 30 records and evidence 90 days, lab runs 200. Add owner-scoped direct resolution/paging where justified. Never replace unavailable evidence with the newest record. Existing exact note-review and lab destinations are already implemented. |
| 24 | Unify entry points for learning activities | Recommendation · L | DSA and Interview are primary destinations; workshops and labs sit inside workspace views; project practice will add another entry. Design a small Learn/Practice landing surface that explains “solve a problem / rehearse an interview / build a project / try a lab”, with workspace context and active-session resume. Preserve canonical URLs and ordinary chat. Do not add a separate chat transport or duplicate existing controllers. |
| 25 | Group Settings around decisions | Recommendation · M | Thirteen section links now lead through many long sections; Editors/Telegram will add more. Group Appearance, Assistant, Learning, Connections and Data with clear current-state summaries and stable deep links. Keep each section’s save/recovery boundary, masked secrets and independently loaded errors. Match shortcut order to visual section order. |
| 26 | Give Today a clear primary action | Recommendation · M | Today stacks evening summary, debrief, catch-up, all workspace resumes/plans, suggestions, personal items, readiness and DSA revisit. Prioritize one active task/resume and today’s plan; fold secondary status/history into disclosures without hiding commitments. Keep Learning/Personal labels, optional-section isolation and no automatic acceptance. Validate both empty and heavily populated days on a phone. |
| 27 | Normalize form validation and pending locks | Source-backed consistency recommendation · M | Shared `Field` handles labels/errors, but several older Inbox/workspace/weekly forms differ from recent recovery-hardened flows. For example, corrected Inbox fields/Cancel remain active while acceptance is pending, and invalid minutes have no textual correction hint. Audit these flows; associate errors, focus the invalid field, preserve drafts and prevent conflicting edits/navigation during the actual request. Do not rewrite working forms only to change their appearance. |
| 28 | Make optional-data failures distinguishable from emptiness | Source finding / recommendation · M | `EveningSummaryCard`, `PreparedCards` and `ReturnBrief` suppress failed reads; Today also catches due-recall failure as an empty list. Keep the rest of the page usable, but provide quiet partial-data/retry states. No “nothing due/ready” implication when the data could not be read. |
| 29 | Improve the note-reading workflow | Recommendation · M | Preserve sandbox isolation; add application-owned loading/error/open-download fallback around the frame and an easy compact reading mode. Keep title/version/context visible. Do not restyle arbitrary stored HTML as app UI or add script permissions for convenience. Fix exact revision behavior in 01 before this polish. |
| 30 | Bound growing navigation and lists | Recommendation / backend dependency · M–L | Workspace navigation renders every workspace; thread history renders every returned thread; attempts and catalogue views will also grow. Add find/filter and explicit visible-range/load-more behavior. Label local loaded windows honestly; true older-history pagination must be provided by the backend, not simulated by hiding already loaded rows. Retain selection and draft state. |
| 31 | Make phone and connection setup usable from the app | Recommendation · M | Push and offline explanations already exist. Add a concise setup/checklist with reachable host, private access/login, Home Screen installation, chosen reminder channel and links to actual setup instructions. Show which checks are verified versus instructions. Do not request microphone/notification permissions on page load or imply the sleeping Mac runs jobs. |
| 32 | Return lab output metadata before a run | Backend dependency / recommendation · M | The client currently ships `api/labOutputLabels.json` because `/labs` returns predictable keys without output labels/types. Move label/unit/type to the backend catalogue and consume it. Current advertised prediction choices are numeric; boolean prediction support is a future contract enhancement, not a demonstrated current blocking bug. Cover metadata evolution without requiring a calculation or showing model-generated numbers. |

Evidence anchors: `src/assistant/practice/routes.py`; `src/assistant/retrieval/routes.py`; `src/assistant/research/routes.py`; `src/assistant/workspaces/routes.py:44`; handoff §§7–11 and 14–15; `web/src/features/inbox/{InboxView,PreparedCards}.tsx`; `web/src/features/today/TodayView.tsx`; `web/src/features/today/EveningSummaryCard.tsx`; `web/src/features/me/WeeklyCheckIn.tsx`; `web/src/features/library/{LibraryView,NoteReader}.tsx`; `web/src/features/dsa/DsaPanel.tsx`; `web/src/features/labs/LabsPanel.tsx`; and the DSA/debrief completion handoffs.

## P3 — design, styling and performance improvements

| ID | Work | Effort | Specific recommendation and validation |
| --- | --- | --- | --- |
| 33 | Make labs easier to explore visually | M | Group the ten labs by the returned topic rather than one flat select. For suitable parameters pair precise number inputs with accessible sliders, but keep explicit Run so dragging does not create saved runs. Add Copy static result using returned `table`, and selected computed charts/diagrams where they explain the output. Retain assumptions, units, null/unbounded results and the plain table. |
| 34 | Normalize styling through the existing theme system | M | Audit newer feature panels against all eight presets: border/radius, headings, secondary text, disclosure spacing, status semantics, field widths and wrap behavior. Existing CSS has feature-specific 36/40px minimums beneath the shared 44px control target, and fixed 10px field radii alongside theme tokens. Measure actual targets before alleging WCAG failure; replace unintended overrides through canonical tokens/primitives. Preserve the deliberate structural differences. |
| 35 | Reduce initial JavaScript and unnecessary data work | M | Fresh build’s entry chunk is 492.17 kB / 142.00 kB gzip. DSA/debrief/labs and several settings bodies already split. Profile before moving eager Interview/Library/Me imports behind route-level loading. Today/Inbox also make multiple workspace-related reads; consolidate or invalidate narrowly when measured. Validate first load, navigation, failure recovery and no duplicate streams; no performance regression has been measured here. |
| 36 | Add short task-oriented help and accessible shortcuts | S–M | Explain the difference between a workspace, conversation, attempt, workshop, project task and debrief at their entry points. Offer relevant first actions after onboarding and contextual keyboard shortcuts that do not steal IME or textarea input. Add a concise shortcut/help surface; avoid a forced tour on every return. |

## Suggested delivery batches

1. **Trust and correctness:** 01–05, with targeted behavioral regressions and exact API fixtures. Start the browser evidence work in 10 immediately when a preview is available.
2. **Editor foundation:** 06–07. It unlocks a useful project workflow and gives the owner control over shared files.
3. **Project practice:** 08, then 11–12; reuse Workshops and the editor foundation rather than building parallel implementations.
4. **Small integrations:** 09 and 18–19. Telegram can run independently of the larger project work.
5. **Material → guide → recall:** 13–17 and 32. This closes an existing central learning loop.
6. **Workflow coherence:** 20–31. Backend dependencies 22–23 should be coordinated early; their client controls stay gated until safe.
7. **Design/performance finish:** 33–36, followed by a bounded visual polish and confirmation pass across the actual changed surfaces.

If choosing only one small first change, choose **01, exact note-revision navigation**. If choosing the largest capability to unlock next, choose **06–08, editor-linked project practice**. Do not spend the first batch adding more theme presets.

## Verification and limits

Fresh checks for this review:

| Check | Result |
| --- | --- |
| `npm --prefix web run typecheck` | Passed. |
| `NODE_OPTIONS=--no-experimental-webstorage npm --prefix web test -- --run --maxWorkers=2` | 445 tests passed across 93 files; 49.85 seconds. |
| `npm --prefix web run build` | Passed. Entry JavaScript 492.17 kB, gzip 142.00 kB. |
| Preview start with in-memory fake API at `127.0.0.1:5183` | Blocked: `listen EPERM`. No browser interaction or device verification was claimed. |
| Existing screenshot inspection | Historical phone Settings and desktop Workshops inspected for prior visual direction only; they do not prove current themes/features render correctly. |
| Current backend runtime | Nothing listening at `127.0.0.1:8000` at review time. Backend routes were inspected as source, not represented as a connected running deployment. |
| CodeGraph | Existing 428-file index used for indexed structure/context. Newer DSA/labs/IDE/project modules and non-code design/docs are incompletely covered; focused native reads filled those gaps. No index rebuild. |
| Design detector | Impeccable context engine could not initialize its cache under current permissions. Existing DESIGN.md/UX-CONTRACT.md and source were read directly; no fresh detector score is claimed. |

Quality assessment, without an unsupported numerical health score:

| Dimension | Established from source | Still to establish |
| --- | --- | --- |
| Accessibility | Shared labeled fields, native controls/dialogs, focus styles, skip link, status regions and reduced-motion rules. | Current screen-reader, focus/zoom/touch measurements; completeness across newer feature states. |
| Theming | Central tokens, eight structural presets, mode persistence and contrast tests. | Full rendered preset matrix, long labels/content and embedded-frame boundaries. |
| Responsive design | Mobile shell, wrapped tabs, feature-specific responsive rules and historical captures. | Current phone keyboard, nested scrolling, dialogs and DSA/debrief/lab layouts. |
| Performance | Build sizes and existing dynamic chunks. | Measured first load, interaction latency and network behavior with realistic records. |
| Implementation integrity | Coherent personal study tool, shared primitives, guarded paid work, source isolation, extensive recovery tests. | The missing backend/frontend bridges and cross-device dependencies listed above. |

The two source-level correctness scenarios need dedicated regression reproduction during their fix. This review does not claim they were demonstrated through a live browser. Passing existing tests means the current automated baseline is healthy; it does not disprove missing integrations or establish WCAG compliance.

No paid model/LeetCode/search call, external message, dependency install, commit, push, deployment or owner-data mutation was performed. Code execution, multi-user administration and deferred roadmap features were not counted as frontend omissions.

## Implementation status — 25 October

This ledger supersedes the original “gap” labels above. Implemented means source changes and focused automated verification; it does not imply phone or rendered-browser validation.

| IDs | Current state | Remaining work |
| --- | --- | --- |
| 01–08 | Implemented | Current rendered/editor-device checks remain under10. |
| 09 | Deferred by owner | Telegram linking can be handled through backend intervention. |
| 10 | Partly verified in browser | Preview now starts. In-app browser checked responsive layouts, all eight Appearance presets in light/dark at320px, draft survival and Escape focus return. Physical phone keyboard/audio, populated project flow and full accessibility remain unverified; see 2026-10-25-browser-validation.md. |
| 11–19 | Implemented | Guide history remains known-job recovery because there is no jobs-list API. Practice wishes link only known loaded catalogue tasks. |
| 20–21 | Implemented | Inbox refresh/invalidation and exact existing exercise/source-revision destinations; legacy prepared references lacking revision explicitly fall back. |
| 22 | Implemented | Capability-gated Skip checks the viewed step/latest event atomically and uses operation receipts. Notes/code/case writes have receipts. Interview-to-DSA-tutoring switches both lifecycles and thread role in one transaction. Lost responses reconcile without replay; composer stays mounted. Older servers retain disabled Skip. |
| 23 | Partly implemented | DSA-event/interview-score evidence now returns its exact parent session_id; UI checks that session directly and verifies workspace identity, avoiding history scans. Older responses keep exact-match legacy lookup. Exact owner-scoped lookup now opens older interview-score, DSA-event, review-mark and lab evidence through existing eligibility/dispute rules. Debrief history has true cursor paging. Other evidence kinds retain the90-day legacy fallback. |
| 24 | Implemented | Optional Learning activities overview uses canonical destinations and explicit workspace context. |
| 25 | Implemented | Settings has functional disclosures/stable anchors and Appearance is a separate dialog. Groups begin open and support one-click collapse/expand; section links reopen their group, with independent saves/drafts mounted. Phones use a compact native section picker; desktop keeps shortcuts. |
| 26 | Partly implemented | Active project and resume/plan work take precedence over summaries. Readiness details now fold behind a disclosure; failed readiness reads are named and retryable. Populated live-day/device validation remains open. Commitments remain visible. |
| 27–29 | Implemented | Correction locks/associated errors, optional-read recovery and sandbox-preserving note reading. Iframe load is not represented as proof of HTTP success. |
| 30 | Partly implemented | Workspace index/thread lists use filtering and loaded windows; rail bounds20 plus active workspace. Attempts now have a20-item loaded window and local filter, preserving previously opened editors. Debrief history now has server cursor pagination; attempt/lab-history paging remains a separate follow-up. |
| 31–33 | Implemented | Phone guidance states owner checks; labs expose static metadata, topics, exact-result comparisons and copy. Optional sliders deferred. |
| 34 | Partly implemented | Existing theme tokens retained; unintended36/40px control minimum overrides raised44px. Actual all-preset/device measurements remain under10. |
| 35 | Implemented measured split | Interview, Library, Me and learning overview use recoverable route modules. Build entry reduced from537.83kB to471.39kB (gzip154.30→137.67kB) before final verification. No runtime speed claim. |
| 36 | Partly implemented | Learning overview gives task-oriented context. New global shortcuts remain optional; existing composer IME behavior preserved. |
