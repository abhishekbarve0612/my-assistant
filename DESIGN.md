---
version: v3
name: Assistant
description: Three selectable styles, Rooms, Companion and Desk, with light, dark or system appearance.
colors:
  background: "#f7f3ec"
  surface: "#fffdf9"
  text: "#23211e"
  muted: "#5e574d"
  line: "#e6ded1"
  primary: "#2f5d3a"
  on-primary: "#ffffff"
  selected: "#e7eddc"
  danger: "#9f4138"
  mark-mistake: "#a33a2f"
  mark-missed: "#9a6400"
  mark-clarity: "#2f5f99"
  mark-good: "#3f7a3a"
typography:
  body:
    fontFamily: '"Roboto Variable", "Segoe UI", sans-serif'
  reading:
    fontFamily: 'Georgia, "Times New Roman", serif'
rounded:
  control: "12px"
  composer: "24px"
  card: "14px"
---

# Assistant design context

## Personal Mac shell — 9 November 2026

The native shell preserves the web client's themes and settings. Mac configuration uses
standard system SwiftUI forms, explicit accessible field labels, keyboard menus and a
single Settings sidebar. Native Focus sessions share one controller/view between Settings
and the session window. Reminder and Guard are distinct choices; the optional floating
material strip sits within the screen's visible area and does not claim to be a system
Dynamic Island. It is nonactivating, includes break/emergency controls through its menu,
and has equivalent menu bar/session-window actions. A task's reported completion and a
timer interval remain separate states. No permission is requested on first launch;
notifications and login startup are owner actions.

## Dedicated Notes workspace — 6 November 2026

Notes is a first-class Learning destination at `/notes`, beside Library. It creates articles
through the shared notes engine; the canonical Library reader owns saved output. The page
uses existing theme tokens, typography, fields, buttons and native selects. A wide request
field leads into source intake, an editorial review and generation status. The three-step
progress indicator describes actual workflow stages. Natural page scrolling keeps longer
clarifications usable on phones; at 640px controls stack without changing their order.

Preparation offers recommended approaches and optional resource-aware questions. Generation
replaces the review with progress and the saved-article link; returning after a failed run
preserves answers. Drafts and sealed pending commands are workspace-scoped. Reading progress
never dispatches work. Unknown uploads are checked through an authenticated import receipt;
if missing after refresh, the original file is reselected and its digest verified. The
existing assistant entry points and inert HTML reader remain shared. No new visual theme.

Unconfirmed provider results have an explicit Set this request aside disclosure. Its action
keeps the job under Earlier requests and returns to material or the saved approach, without
implying cancellation or settled charges. Earlier status reads do not retry work. Partial
research imports stay visible even after preparation fails or is cancelled. Authentication
and rate-limit errors while checking a lost response preserve the original command identity.

## Approved UI/UX refinement — 28 October 2026

Color follow-up: the owner preferred the fuller pale card treatments in reference candidates B and D. Activity surfaces now carry their category tint across the whole card, with a slightly deeper related shade on setup buttons and icon tiles. Category ink colors the text; hover returns the button to the lighter card shade with an underline. Shared opaque `--activity-<category>-action` tokens provide independently checked light/dark button colors. Vellum/Atelier keep ruled, square geometry while also receiving the soft fills. This is a color-only continuation on the same isolated branch.

The owner approved the coordinated refinement in `docs/superpowers/specs/2026-10-28-ui-ux-refresh-design.md` and additionally requested color. It is developed on `codex/ui-ux-refresh`, with a separate demo preview; the original checkout/view remains unchanged.

Navigation groups existing destinations into Your day, Learning and Practice, keeping Workspaces and Settings reachable. Studio renders those groups inline in its masthead. Today uses compact empty plans and workspace shortcuts; only saved bookmarks appear as resume points. Matching suggestions have deliberate focus shortcuts. Acceptance stays distinct from fitting a task into today's plan, and updates do not remount minutes forms.

Learning activities leads with an explicitly selected workspace, one prerequisite message, and five activity choices. The workspace panel uses the shared blue activity surface. Existing self-hosted typography, icons, primary-action colors and preset geometry remain canonical. Category identity uses blue (DSA), sage (interview), amber (project), teal (labs) and olive (workshops) through `--activity-<category>-ink/surface` tokens in `web/src/theme/tokens.css`. Opaque light/dark pairs are contrast-checked across all sixteen preset/mode combinations. Categories always have an activity name and icon and do not communicate grading or status. `web/src/learning-experience.css` owns the shared hierarchy; themes.css continues owning preset structure.

Material promotes Add material, revealing the existing source form without submission, and retains one New note action. Confirmed empty source/note collections get contextual guidance. Global Library stays note-centered and links to workspace Material. Editors, readers, source drafts and sandboxed HTML retain their existing owners. Chat keeps a separate title row and wrapping control groups, with the existing composer and session-tools boundaries.

## Current direction — 17 November 2026

Rooms, Companion and Desk are three independent, selectable styles of the entire app.
All three ship; they are not alternatives awaiting a winner. The owner's supplied
Today screenshots are the visual reference. Keep one shared set of behaviors and
saved data, with each style changing presentation without remounting work.

| Style | Character | Navigation | Feature-page treatment |
| --- | --- | --- | --- |
| Rooms | Colored rooms, clear icons, generous rounded cards | Side rail; phone dock | Room-colored subject/activity cards and quiet working surfaces |
| Companion | Deep green or cream, golden face, friendly choices | Floating dock; phone dock | Existing decorative face, rounded surfaces, spacious introductions |
| Desk | Paper, envelopes, tabs, restrained handwritten accents | Top tabs; phone dock | Paper subject cards, handwritten headings, soft shadows |

Room identity uses `--room-{today,study,write,notes,practice}` and its `-ink`,
`-strong`, `-on-strong` variants in every style/mode. Active content stays upright;
handwriting and larger illustration moments belong to entrances, not long text
or editors. The Companion face is decorative, using real streaming/drill state
for optional thinking/happy expressions. Reduced-motion removes its animation.

Appearance uses `assistant:appearance:v1` with `{style, mode}`. Rooms + System is
the default; old theme choices migrate to Rooms. Light/Dark/System, boot-script
parity, cross-tab synchronization and session-only fallback remain intact. Style
changes never dispatch work or alter the owner's writing. Old eight-preset
structure was intentionally removed; earlier dated notes below are historical
where they describe those themes or the former navigation.

## Current feature hierarchy

Study uses subject cards and an optional saved next step. Conversation modes stay
visible; role, settings, creation, Focus and width live under Conversation options.
The message log/composer remain mounted. Drill progress reports question position,
not learning mastery, and End drill stays available.

Notebook is the entrance to editable pages, Make notes from material and Saved
reading. Their existing routes and representations remain distinct. New page is
the primary action; notebook administration is secondary. Write retains its letter
composer and Focus and provides Read letters; its navigation badge counts letters
only, while Inbox retains the combined count.

Practice offers an activity before asking for a subject. Existing subject/topic
links and maps still work. Choosing a card starts no model or session work.
Settings starts with Look & feel and folded Replies & voice, Daily help, Advanced,
and Your data groups. Existing section links reveal the target group; model,
spending and connection fixes remain directly addressable.

## Information architecture

Primary rooms are **Today**, **Study**, **Write**, **Notebook**, and **Practice**. Other destinations remain under More; Settings stays directly available. A workspace has five subviews: **Conversation**, **Material**, **Practice**, **Workshops**, and **Decisions**. On wide screens Material can sit beside Conversation. Workspace tabs wrap at narrow widths. URLs are stable paths (`/workspaces/{id}/threads/{thread}`, `/library/notes/{id}`), so refresh and back/forward restore the view.

First run (About me `onboarded_at` is null) opens onboarding before anything else; it can be skipped and resumed from Me. Off loopback, an unauthenticated session shows only the login page.

## Token ownership

`web/src/theme/tokens.css` owns palettes, typography, radii, semantic state and room tokens. `web/src/styles.css` owns shared layout/spacing; `styles-shell.css` owns the three navigation frames; `styles-today.css` owns Today; `styles-pages.css` owns shared room entrances and card treatments. Feature styles own editor/reader geometry. The frontmatter describes Rooms light, not a second runtime palette. Semantic review colors remain paired with text/icon labels.

## Layout and widths

- **1440 / 1280:** 248px rail, thread column 232px, conversation centred at 760px max line length.
- **768:** below 1100px the rail narrows to 216px and the thread list becomes a horizontal strip above the conversation, so the conversation keeps its width.
- **360:** the rail becomes a top bar with a menu button that opens navigation in a modal sheet. Every control keeps a 44px target. Usable, not optimised (phone companion is V2).

Preset layouts may adjust the rail, page measure and thread placement as listed above. The conversation owns its own scroll; the composer stays outside it and grows to 160px.

### Spacing and hierarchy refinement

Runtime spacing uses `--space-1` through `--space-6` in `web/src/styles.css`: 4, 8, 12, 16, 24, and 32px. Related labels and controls use 8–12px gaps, panel content uses 16–24px insets, and separate sections use 32px. Buttons retain a 44px minimum height with room between icon and label; long labels wrap inside their control. Text actions also keep a 44px target.

Learning maps use the same hierarchy: 16px starter titles, 14px descriptions with 1.65 line height, 8px between title and description, and a separated footer for topic count and the Propose map action. Two columns become one when the map's available width is 640px or less. Map creation, topic breakdown and session closing use the shared Field component. Daily-session styles load with the session itself. Preset fonts, colors and geometry remain owned by the existing theme system.

Single-select controls keep native menus and keyboard behavior while the shared stylesheet paints the closed control's chevron 13px inside its edge and reserves 40px of trailing space for it. Forced colors restores the browser arrow. Checkbox/radio inputs are excluded from text-field geometry and cannot shrink in flex rows; ordinary checkbox labels keep a 44px target and align the box with the first text line.

Today uses the full available row for resume cards, with a primary Continue action and visibly separated daily plans. An empty plan offers a direct conversation link when time is available. The library index stays quiet when empty; the main pane carries the reading prompt. Settings has section links and side-by-side preference choices on larger screens, stacking at phone widths. The library title remains visible on phones, and thread creation stacks its fields rather than squeezing them into a narrow row. These refinements preserve the palette, typography, routes, and domain behavior.

Thread creation is a native disclosure on phones, initially closed to leave room for conversation. Its fields remain mounted when collapsed, retaining the unfinished title and selected role. It opens on entering desktop widths; the desktop form remains visible. Me has section shortcuts, a compact About me card with expandable profile details, and a separate routine-settings group. Work hours, routine entries, and goals are displayed as lists inside the profile. The Library toolbar provides the single **New note** entry point; the empty reader directs the owner to it.

Interview setup groups topic/level and session preferences separately. When the server reports the interview sessions route is missing, the page shows one availability explanation and a retry action. Other loading failures leave setup accessible and show a contextual history error. Standard secondary action rows and compact forms use the shared 44px button height and 12px horizontal insets.

Session aim and parked-question inputs use the same 44px fields as the rest of the app. Parked questions and explanation preferences stay behind native disclosures with 44px summary targets. Expanded session controls scroll within a bounded panel so the composer remains reachable. Thinking partner shows a short explanation when selected; it helps weigh options while leaving the choice with the owner.

DSA practice and editor tools occupy the shared conversation layout, alongside its message log and composer. A native disclosure starts collapsed on phones and open on desktop; collapsing retains working notes and unsent chat. Its summary keeps tutor progress or the interview clock visible. Expanded tools own their scrolling and yield height to the composer. The horizontal thread strip keeps stable item widths and limits titles to two visible lines, with full accessible names and title text.

Regular live interviews use the same conversation layout. The timer and current question remain visible; a long question has its own keyboard-accessible scroll area. Interview/editor tools start folded on phones or when the available pane is shorter than 700px, including below Studio's masthead. The owner can expand them. Completed sessions return to natural-height reading; practice feedback stays mounted across ending and reads the final result. Switching to tutoring retains the same composer and its draft while applying the server-confirmed role.

Question-bank state buttons use the shared segmented-control tokens and pressed state. Manual question entry and practice answer revisions use `ui/useRevealedFormFocus.ts`: deliberate opens reveal and focus the first field, cancellation returns to the opener, and initially recovered forms do not steal focus. Confirmed question saves name the returned approval state and prepare the field for another entry. Pending saves lock the form.

Workshop setup spans the page above the workshop list, giving the project brief and optional owner-written steps room to breathe. The list and current workshop sit side by side on larger screens and stack below 1000px. Submission fields, reviews, hints, and reference confirmation share the normal spacing and touch targets. The decision journal groups a new entry into the choice, assumptions, and follow-through; saved cards separate assumptions from the chosen option and outcome. Successful workshop creation and decision saving collapse setup and return keyboard focus to its summary. Failed requests keep setup open with the entered text. No review or submission is described as executed code.

## States

Models follows Appearance with a saved-selection summary and a labeled native primary-model select. Save and Discard are explicit; an unsaved selection uses the shared draft recovery without applying itself to the server. Drafts with an obsolete saved-model base are not restored. The app confirms a save by reading the server setting back; uncertain saves require a reload before another mutation. The synced nested model contract supplies the configured model, next serving model, fallback, stage assignments, provider reasons, prices and tool support. Unavailable models and unpriced paid choices are disabled; chat-only models explain their limitations. Unknown metadata stays unreported. Unavailable-provider reasons and server-controlled stage assignments are available in native disclosures. Demo mode stays visibly separate from the saved model override. The feature reuses existing form, button, notice, draft, and spacing/color tokens. Contract evidence is in the model/voice integration handoff and recorded responses from isolated FastAPI routes.

Voice follows Models in Settings. A quiet connection summary distinguishes local speech from browser read-aloud. Voice choice, speed, language and automatic reading have an explicit Save/Discard flow; rechecking the server retains unsaved choices, and an uncertain save requires a reload. Unsaved choices recover across navigation only while their saved-settings base still matches the server. Failed local storage warns before leaving. Reply tone remains in Preferences under that name. Voice settings and usage details load in separate chunks while their section headings remain present for keyboard/deep-link focus.

Spending includes a read-only Cost history with 7/30/90-day periods, recorded USD charges, per-model unpriced counts and an initially collapsed daily/token table. Amounts retain microdollar precision; unknown charges never imply free usage. Daily dates retain the server's owner-local calendar date. Model rows expand ten at a time and daily rows twenty-five at a time, with horizontal overflow owned by each focusable table region. Refresh/period failures retain an explicitly labeled last-loaded report and leave budget drafts alone. CSV export uses the selected period, has its own failure status and never navigates away on an error. Voice, mail, capture, research and usage bodies load separately beneath stable section headings.

Gmail has an explicit Refresh Gmail action after OAuth or background scans; refreshing retains an unsaved label. Pending mutations lock related fields, errors use the shared error notice, and successful actions use a live status. Disconnecting with the option to drop open imported to-dos uses an object-named confirmation; keeping to-dos remains the default. Extension capture keys are masked initially with Show/Hide and Copy actions. Browser capture setup remembers its device ID beside the existing token so a confirmed revocation clears its local setup state. Research price fields lock during saves and retain refused values.

Replies offer Read aloud only when voice features are enabled. The active reply has Stop read-aloud plus loading/playing feedback. Speech removes Markdown/code/URLs and splits long replies below the backend limit. Local speech failure can use the explicit browser fallback, with a status message. Automatic reading requires opt-in and a newly completed reply in the visible conversation; history never starts playing on load. Local recording opens the microphone only after a click, stops tracks when finished or canceled, and appends transcription to the latest draft. Changing tabs, sending, unmounting or hiding the page cancels native recording/playback and ignores late results. Browser dictation remains available when local recording is unavailable. These flows use the shared button/notice primitives and existing tokens; no backend voice implementation is duplicated.

Every async view has explicit **loading**, **empty** (names a first useful action), **error** (says what still works, offers Retry), and for replies **streaming**, **stopped**, and **failed**. Copy is plain and neutral; no guilt, streaks, or scores.

- A failed send keeps the draft in the composer and says why. Nothing is resent automatically.
- A dropped reply connection reconnects from the last sequence it saw; it never reposts the message. After three failed reconnects it shows a Reconnect button.
- Provider unavailable or budget exhausted: the composer explains that replies are paused and lists what still works (library, notes, Today, practice), with a link to Settings.
- Tool activity shows as one compact line per call ("Searching your sources…"), never private reasoning.


Conversation drafts and pending-send receipts use the shared local recovery layer. A deliberate retry of an unconfirmed send keeps its original text, role and request ID; a newer draft is retained separately. Reading older messages disables token-by-token scrolling until Jump to latest is chosen. Completed and partial replies can be copied, and reported stream costs distinguish exact, partial, unpriced and unknown usage. Dictation exposes starting/listening/stopping states, permission and device errors, and cancels microphone input on sending or leaving the conversation; it never sends text automatically. Recovered and dictated text resizes the composer through the same layout path as typing.

Workspace tabs retain the selected conversation and its running reply, rather than selecting the newest thread on return. Hidden conversations continue receiving their reply but stop dictation and do not scroll the page as text arrives. Session aims and parked-question drafts recover per thread with stable request IDs; failed saves retain writing, and an explicit successful save clears only its own draft. Session controls lock during mutations, expose read/retry failures separately from confirmed saves, and reject superseded read results. The conversation composer stays usable when optional session controls cannot load. Completion feedback uses a visible live status.

Assistant replies render Markdown as semantic React elements. Reply headings start at h3 beneath the page and conversation headings. Lists, quotes, emphasis, inline code and comparison tables use the shared typography and ivory/sage tokens. Code blocks show a quiet language header, a keyboard-focusable horizontal reading area and an explicit Copy code action; copying waits until the reply settles and reports success or a manual-copy fallback. Tables scroll within their own boundary. Whole-reply copying retains the original Markdown, and user messages stay plain text. A pinned Marked lexer supplies tokens without mounting generated HTML. Raw HTML remains literal text, executable link schemes are rejected, internal links use the router, and remote images are opened deliberately through links instead of loading in the transcript.

Memory and data controls are reached through two initially collapsed disclosures in Settings. Their data loads on first expansion, and remains mounted when collapsed to retain unfinished input. Deletion remains an explicit object-named confirmation; cancellation never submits a form. After deletion, workspace navigation refreshes. If personal-space lookup fails, normal learning records remain selectable with a visible partial-data notice. Spending-limit controls load independently of the usage report, and a failed usage refresh never reverses the displayed result of a successful limit save. In-app navigation updates the document title and moves focus to main; malformed URL encoding opens the normal missing-page state. Failed direct-note resolution never opens another workspace's library.

A paused chat links directly to Models for configuration/provider/pricing issues, or Spending for budget issues. Settings section headings accept programmatic focus without entering the Tab sequence. Section links work on initial load, within Settings, and through history navigation; clearing the fragment returns to the top of Settings. Returning to chat retains the unsent question and does not dispatch it. Composition-confirming Enter stays in the editor, including WebKit's keyCode 229 case. The composer associates its instructions and length errors with the textarea. Source-folder fields remain locked during mutations, errors clear after a successful retry, and addition/removal has a live completion status.

## Accessibility

Keyboard reaches everything in DOM order; visible 2px focus ring. Landmarks: `nav` rail, `main` content, one `h1` per view. Streaming text lives in an `aria-live="polite"` region that announces completion, not every token. Reduced motion removes animation. Forced colours restores borders. Voice input uses local MediaRecorder transcription when enabled/available, with browser speech recognition as the existing fallback. Unsupported microphone controls are hidden; keyboard input stays available. Review marks are focusable; each mark's message is its accessible description and shows on hover or focus.

Evidence labels say only what was observed: Self-reported, Work submitted · not run, Reviewed against a rubric. Nothing is called tested or mastered, completions are not evidence, and there are no streaks. Missed work is offered as smaller / not today / drop in neutral words. Personal goals, practices, to-dos, and reflections show only in Today and Me, never in a workspace's Practice or Material.

Stored HTML (study guides, imported notes, polished versions) is only ever shown in an `<iframe sandbox="">` loading the server's inert view route (or `srcDoc` for a polished preview). It is never mounted as app markup; text is extracted with `DOMParser`, which runs nothing.

Library navigation brings a selected note's heading, or its unavailable/error state, into the reading pane. Version selection keeps keyboard focus in the picker; background refreshes do not move it. Explicit New note, Edit, Write my note on this, and Resume draft actions focus the title and bring the editor into view. Cancel returns to a connected opening control or the reloaded reader. Automatic draft restoration retains writing without requesting keyboard focus. Note and material fields keep bounded textareas with internal scrolling; guide options use full label rows with 44px minimum targets.

## Canonical components

- `web/src/api/`: `client.ts` typed routes, `contracts.ts` shared types, `errors.ts` ApiError, `stream.ts` turn-event reader (from workstream A), `fake.ts` in-memory API for tests and `VITE_FAKE_API=1`.
- `web/src/router.ts`: small path router.
- FastAPI's bare 404 (an address that isn't an API route) becomes `ApiError` code `route_missing`; readers treat it like `not_found`. Views no longer carry "not installed yet" states: every route the web app calls exists on main.
- `web/src/features/`: `auth`, `workspaces` (shell and rail), `conversation` (`useTurns` owns send/stream/stop/reconnect), `settings`, `me` (onboarding), `inbox`, `today`, `library` (browser, reader, editor, studio), `review` (marks and review panel), `sources` (sources list and material references), `today` (plan per workspace, commission/recall/resume/catch-up cards, local-date and reminder-notification hooks), `practice` (attempts, feedback, repairs), `me` (About me, personal goals and practices, routine and reminder settings, reflections, weekly check-in).
- `web/src/ui/`: Button, Icon, Dialog, Notice primitives. Button defaults to `type="button"`; intentional form submission requires `type="submit"`.

## Recovery behavior checkpoint

Reminder, budget, research-price, material, reflection, decision, workshop, practice and onboarding writing has explicit recovery and read/retry states. Confirmed saves clear only their own draft. Uncertain writes require a server read before another mutation. Workshop archive names the work in a confirmation; paused background checks offer a manual status refresh. Optional settings bodies load through DeferredPanel so a failed module leaves sibling settings and drafts usable. See `docs/build/2026-10-24-codex-ui-recovery.md` for precise ownership and verification.

## DSA practice — 24 October 2026

The owner approved the independently reviewed DSA UI proposal. DSA practice has a launch/history destination, while solving keeps the canonical workspace-thread URL and the existing conversation mount. A small context panel owns its bounded scroll above chat; problem, steps, notes, submissions and answer-key details use native disclosures. It uses the existing theme palette, type, spacing, buttons and fields across all presets, with no new token system. DSA setup and session controls are separately loaded modules.

Session controls and chat lock each other during dispatch, running work and uncertain outcomes. A failed context refresh leaves the last confirmed record visible but closes chat and disables evidence writes until a successful read. Local drafts survive these transitions.

Tutor progress comes from the server. Skip remains unavailable until the server supports an expected-step/revision check. Interview pause/expiry preserves local writing; explicit Finish practice queues the recap. The session role stays fixed. Real interview suppresses assessment activities and live flags until ending, including streamed tool labels and active history rows. Tags, hints and pattern suggestions are omitted while solving.

Notes and chat share one microphone owner; late dictation is ignored after ownership changes. Notes, code and case-report drafts recover independently. Appended evidence is never automatically resent. An uncertain write re-reads the record, and unresolved results require explicit acknowledgement before another write. Code and predicted test cases are not described as executed; reported verdicts stay self-reported. Recap marks keep their quotes and distinguish Not assessed from Wrong.

The API source arrived in the checked-out branch during verification; this frontend task performed no backend merge. The current message API lacks ordinal metadata, so live feedback uses a labeled fallback where exact message positioning is unavailable. Actual isolated API snapshots supplement the deterministic fake. Backend connection prerequisites and browser limitations are recorded in `docs/build/2026-10-24-codex-dsa-ui.md`.


## Daily debrief — 24 October 2026

The auditor is named Daily debrief in the approved product plan. Its source and handoff arrived at `e070107`, superseding the earlier source-unavailable checkpoint. A compact Today card reads existing practice feedback: strength, noticed patterns and one improvement, with text labels using the existing green/red/amber/blue review semantics. Narrow screens show the first strength and finding, with an explicit Show all disclosure. Clicking a line opens the shared evidence sheet; original quotes remain literal text.

No debrief means no card. Writing uses quiet status and bounded read-only polling. Settings and history load independently so failures leave sibling sections usable. Focus suggestions already in the day plan remain there; shared commission cards offer acceptance, a smaller version and Not now for suggested items. Card-only tasks keep reason, effort and finish condition beside their destination.

Correction explains its effect on future evidence. Non-replay writes retain recovery intent, and an uncertain sheet can be closed to reach the saved-record check. Tone feedback reports the server's resulting tone/task limit. Look over today so far appears after 17:00 in the owner's configured timezone; generation is explicit, has no tasks and never retries automatically. Me's dated history reads stored records without generating more work.

Evidence without enough destination metadata remains inspectable in the sheet with an honest opening limitation. Do not infer note/session IDs or send lab work to the workshop page.

## Scenario labs — debrief continuation

Lab tasks open a separately loaded panel inside workspace Practice. Reuse the existing fields, native selects, buttons, disclosures and semantic tables. Preserve exact workspace/lab/run IDs in URLs; historical results are separate from editable parameters. Assumptions and prediction units precede the explicit run action. Server arithmetic determines outputs and feedback; the interface does not simulate the model or infer evidence of mastery.

Drafts are scoped to workspace/lab. Uncertain runs retain a sealed receipt and lock input until resolved. Before any dispatch/retry, check for a newer persisted tab state; an older completion may clear only its own receipt. Presets never run automatically. Reading evidence/history never reruns a scenario. The lab panel uses natural page scrolling and bounded table overflow under the existing theme.


## Cited note reviews — debrief continuation

Evidence links open the exact note, saved review and mark. Reuse the note reader, mark legend, saved-review selector and existing focus treatment. The cited mark receives a text badge and keyboard focus after loading. Older reviews retain their quotes and earlier-version labels; unavailable citations never silently open a newer review. A sole saved review is selectable when an invalid citation needs explicit correction. Manual selection and explicit new requests update the URL, clearing obsolete mark identity.

### October 25 frontend continuation

Keep the existing preset system and native control language. Appearance now lives in a shell dialog; Settings uses collapsible functional groups with stable section shortcuts. Editors stay a compact disclosure. Project practice uses the existing cards, notices, fields, draft recovery and canonical workshop detail rather than a separate visual system. Active project work is surfaced near the top of Today and within its related conversation. Optional data failures remain local and retryable. New lab comparisons visualize only returned numeric outputs; the original table remains available.


## Conversation space — 26 October 2026

The owner approved replacing permanently visible thread setup with a compact New thread dialog. Name and role are enough to start; Set up this session optionally adds an aim. Workspace explanation defaults carry over. Editor setup remains available later. Failed optional setup retains the created thread and offers an aim retry or Open thread, without another creation request. Closing the panel preserves its unfinished choices within the workspace.

Ordinary chat uses one compact role selector and a Thread settings dialog for the session aim, parked questions, workspace explanation defaults, and editor tools. Once opened, settings stay mounted while hidden so drafts and folder operations survive closing. Specialized interview and DSA controls retain their own lifecycle and role rules.

Threads toggles the loaded list independently. Focus hides primary navigation, workspace tabs, return context, the thread list and side material, preserving the conversation, stream, drafts, selected note and prior sidebar choices. Workspace and thread names remain in the compact header beside Exit Focus. Focus is temporary view state and resets on leaving workspace conversation routes. Existing tokens and structural themes govern all surfaces; no new visual system or setup wizard is introduced.


## Companion integration — 31 October 2026

Practice & learning help is an optional native disclosure above the existing conversation. It shares the conversation height budget (up to 45%) and owns its scrolling, so ordinary writing remains available. Collapsing practice and entering Focus preserve the composer and feature drafts. Activity, stuck help, scene and mission controls use the existing palette, field and button primitives across the eight themes. New capabilities are hidden until their separate server flags are enabled.

Activity controls distinguish a definitive rejection from an uncertain send: preserve writing in both cases; retain the same sealed command/request ID only for uncertain sends. Pending generation acquires its answer format when ready. Assistance describes recorded eligible work, excludes disputes, and becomes uncertain after ordinary tutor prose that may contain the answer. Optional global starters certify a current lesson only through reviewed relevance mappings.

Structured SVG drawings keep readable logical-pixel labels in a local keyboard-focusable scroll region, with bounds around the current step. Back/replay changes visible elements while preserving exposure history and owner marks. Native label/connection forms and an ordered text description provide an equivalent path. The note reader keeps its inert iframe unchanged; exact-revision teaching marks and skim content live beside it. Skim includes a text diagram equivalent and explicit unavailable/missing-question notices.

Habit proposals/check-ins stay in Me. Listening, smaller actions, pause and drop remain explicit choices; check-in care reports suppress scoped encouragement. Communication rehearsal opens under the canonical `/chat?rehearsal=...` Talk route and uses the same composer/voice ownership. The simulation label remains visible, finish/end is immediate, and an optional separate feedback request uses the existing budget with cancellation available. Its observations quote actual owner words; listening mode has no unsolicited alternative or experiment.

Browser samples and their limits are recorded in `docs/release/2026-10-31-companion-delivery-evidence.md`. These additions do not constitute an eight-theme/all-device certification or a new visual redesign.


## Conversation reading and recovery — 2 November 2026

The owner approved the screenshot-based refinement recorded in `docs/superpowers/specs/2026-11-02-chat-focus-recovery-design.md`. Focus hides the title, role, thread/session setup, learning tools and surrounding navigation while preserving mounted drafts and streams. A corner Reading options button opens the shared dialog with Exit Focus and device-local width: Reading (760px), Wide (960px, default), Full. The message column and composer share that measure; width and viewport changes retain the reading anchor or follow the latest reply.

Outside Focus, primary navigation can collapse to a labeled, keyboard-accessible icon rail. Threads remain a vertical left panel on wide windows and an on-demand dialog drawer at 1100px and below. The app follows the available visual viewport height; chat owns its scroll, the composer stays near the bottom, and routine keyboard/voice status shares one wrapping footer. Jump to latest floats inside the message pane and never changes composer geometry. Reply utilities and cost metadata align right; assistant rules are quieter and short bubbles use less padding. `web/src/features/conversation/chat-layout.css` owns these cross-preset geometry refinements.

A lost stream reconnects to its existing turn. Explicit Retry reply and Continue reply use server-provided recovery metadata and retain the accepted user message. Failed empty replies and errors survive history reload. An unconfirmed recovery retains one request identity across refresh and must be checked before another send; resolving an older receipt preserves the actual current stream and history order. Spending setup links accompany recovery actions so correcting a limit does not strand the accepted request.

Recovery currently applies to the latest ordinary interrupted text reply and supported reply limits. It runs a bounded model call without tools, using current spending/session admission. A turn that used tools, a simulation or a specialized practice/interview workflow is excluded to avoid repeating saved changes or bypassing lifecycle rules; those retain ordinary follow-up/session controls. No paid evaluation was run. Browser checks used isolated demo data, including 1280×720, 1280×600, 1280×400 and 375×640; the owner's Dia toolbar behavior and every preset/device combination are not certified by those samples.


### Conversation control follow-up — 2 November 2026

Reading-width labels retain the shared 8px field gap so the 2px keyboard outline with 3px offset has clear space above the select. Native dialog focus placement and browser `:focus-visible` behavior remain intact. The shared Button supports `busyContent="replace"` for fixed-size icon actions; conversation Send uses it to show one centered spinner while acceptance is pending, with the accessible name Sending message. Ordinary labeled busy buttons retain their text and inline indicator. Once accepted, the existing Stop control handles the running reply.

The Threads toggle sits in the upper-right corner of the thread panel, separated from its Threads heading. Its quiet, unboxed 16px chevron points left to collapse the panel. The surrounding 44px click target stays visually unobtrusive; keyboard focus remains visible. When closed, a right-pointing chevron stays at the left edge of the chat to reopen it, with reserved title space. Show threads/Hide threads labels and expanded state remain accessible; narrow layouts open the existing drawer and Focus hides the toggle. Session actions remain grouped on the right.


### Navigation identity and module recovery — 2 November 2026

Collapsed primary navigation uses distinct graduation-cap, algorithm-tree and project-case icons for Learning activities, DSA practice and Project practice. Workspace shortcuts retain their folders when expanded and show readable two-character monograms when collapsed, with collision suffixes and full names retained for accessible labels/tooltips. Inbox counts overlay their icon rather than widening the rail. The collapsed geometry explicitly overrides masthead layouts to keep icons centered across presets.

Shared editor guidance uses 14px body text, 1.65 line height, 12px paragraph separation and 16px form spacing within the existing disclosure. This applies to thread settings and specialized editor surfaces without changing folder permissions or actions.

Deferred sections distinguish recognized browser module/CSS-download failures from other module errors. Unavailable app files explain that a rebuild or connection issue may be responsible and offer explicit Reload app; ordinary failures retain section-only Retry. Reload never runs automatically, and the notice asks the owner to save unfinished edits first. An older open document can refer to hashed assets removed by a new build; refreshing to load the current document is the recovery for that state.

### Responsive read-aloud — 6 November 2026

Automatic reading starts from the first complete sentence while a new reply is written. The existing wrapping reply toolbar stays available during streaming and shows Pause/Resume, Stop and a labeled native Speed select for the active reading. Preparing, reading, paused and waiting-for-more-text states use the existing quiet status treatment. Earlier history never starts speaking on load. Speed changes affect local playback without regenerating audio; browser speech applies rate changes to the next sentence. Completed local clips stay in tab memory for up to ten idle minutes with a 50 MiB cache bound and are cleared on logout. Replay starts at the beginning; pause preserves position. Live voice shares ordered playback and cache behavior while retaining its microphone/interrupt controls.

### Conversation feedback audit — 8 November 2026

Settings → Conversation audit owns manual runs, workspace scope, optional explicit paid
allowances, saved progress, controlled resume/cancel, and scoped results. The feature reuses
Button, Field, Notice, DeferredPanel, existing cards and canonical theme tokens; it adds no
navigation shell. Native selects intentionally retain platform popup behavior. Audit styles
live in `web/src/features/audit/audit.css` and introduce no palette tokens.

Personal instructions and app improvements are separate labeled regions within one selected
workspace. Evidence links lead to their source conversations. Personal instructions are
editable up to 200 characters and copy-only; the destination is the existing Thread settings
explanation-preference panel, extended with a free-text proposal field and explicit Remember
confirmation. Unsupported destinations say so. App acceptance means product planning only.
Dismissed suggestions stay hidden unless requested or distinct new evidence is labeled.

Inbox shows one generic, readable summary per completed/paused/cancelled run and links to
Settings results without displaying private excerpts. Mutation request identities survive an
unconfirmed start/resume; Retry same request recovers the saved result. Completed-result
refresh also refreshes evidence, and leaving the page stops polling. Source deletion clears
derived records and subsequent reads. Desktop 1280×800 and narrow 375×812 checks used
disposable sample data; live semantic quality remains unevaluated.

### Audit recovery and Inbox consistency — 9 November 2026

Audit status uses readable headings and a native, labeled reviewed-batch progress indicator.
The form identifies the next-run model and whether it is free or paid; model setup links to
its actual Settings destination. Existing typography, spacing and semantic tokens remain
canonical. Free tool-free extraction failures support explicit resume without claiming paid
billing uncertainty. Unknown paid dispatches remain blocked, including in-flight cancellation.

Unread completed/partial audit summaries contribute to the shared Inbox badge. The main
Inbox empty message waits for the audit list and stays hidden while those summaries exist.
Mark read updates the count after server confirmation and notifies other open views. Audit
list failures leave ordinary profile/action/memory counts usable; private excerpts still
belong only to scoped result views. Visibility changes refresh summaries without dispatching
model work. Desktop and narrow checks use disposable data.

## Letters UI — 12 November 2026

Write is a first-class personal destination adjacent to Today. It uses the existing
reading font and theme tokens, a date, a plain textarea and explicit Send. Enter inserts
a newline; Command/Ctrl-Enter sends. Wispr is ordinary OS text input. Write Focus uses
the same trusted native reading-Focus bridge as conversation Focus, without remounting
the composer. No speech or delayed-send controls are introduced.

Inbox owns a Letters band above its existing suggestions/reviews. Letter replies retain
paragraphs on a quiet paper surface, with collapsible originals/readings and optional
P.S. proposals. Wrap/reopen, private-letter choice, subject editing and explicit deletion
remain separate from accepting tasks. Demo replies label their limitations. Existing
ReflectionView logic remains tested in isolation; Me links to Write instead of exposing
that older writing form. The prototype was approved before implementation.

Implementation uses only existing tokens and controls. Real-model qualitative acceptance
is deferred at the owner's instruction to keep checks free. Browser demo interaction and
native-bridge component tests do not establish actual native packaged Write Focus or
Wispr integration; those remain explicit acceptance checks.


## Study Notebook — 14 November 2026

Notebook extends the existing Learning navigation and theme system. A generous editable
page, compact formatting controls and optional margin annotations support uninterrupted
typing. It preserves Button/Dialog/Notice, native selects, existing typography and
canonical --line/--primary/--surface tokens. Clean/Handwritten is a presentation choice
for the same content; code remains monospace. Focus must preserve the mounted editor.

Draft save states distinguish device persistence from host acknowledgement. Explicit
assistant actions propose reviewed changes and never silently replace owner text.
The 12ui reference-generation attempt failed at its hosted fetch; existing product
identity and the approved specification govern the implementation.

## Usability corrections — 17 November 2026

The owner's hands-on feedback governs this refinement. Notebook is a full-width
workbench beside application navigation; the page list takes one compact column,
and the remainder belongs to the editor/empty writing surface. Its text can keep
a readable measure without constraining the entire workbench to a reading width.

Desk's Today cards form a staggered cluster: resume on the left, Notebook above
Practice, and Write offset alongside them. The visual play comes from placement,
not a straight row, diagonal staircase or exaggerated rotation. Rooms' four room
tiles share a height and its ask textarea fills the card beside the resume point.

More follows its layout: desktop Rooms is an inline sidebar section, retains expansion during navigation and outside interaction, and reveals the active secondary destination on direct entry. Desk, Companion and phone navigation use transient disclosures; destination selection, outside clicks and Escape dismiss them, with Escape restoring focus. Hidden popup links are removed from keyboard/accessibility navigation. Counts remain indivisible, nonshrinking labels; values above 99 display 99+ while accessible descriptions retain the full count. The collapsed-sidebar preference applies only to Rooms. Appearance and
short setup/options dialogs support backdrop dismissal without dismissing busy
or confirmation dialogs. Practice setup separates context selection and actions
with an explicit gap and footer; phone actions stack.
