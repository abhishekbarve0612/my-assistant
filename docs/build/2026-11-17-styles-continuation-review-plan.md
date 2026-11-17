# Three styles: review and continuation proposal

Date: 2026-11-17
Status: approved by owner in chat on 2026-11-17; implementation and verification recorded in the accompanying execution plan.

## Intent

Extend the approved Rooms, Companion and Desk direction through the remaining app.
The owner likes all three existing versions and their illustrations/visuals. Preserve
those as the reference, rather than reopening the aesthetic choice or introducing
a fourth design direction. Make the app feel personal, colorful and mature, with
the underlying machinery less prominent.

This proposal supplements the Claude handoff at
`docs/build/2026-11-17-styles-revamp-codex-handoff.md`. It proposes presentation and
frontend navigation changes only. Backend changes, session recaps and
mistakes-to-warm-up work remain outside this workstream.

## Evidence and limits

Reviewed current source at `5850e50`, the latest three-styles commit, and the
handoff. The working tree was clean before this document was added.

The CodeGraph index supplied older module context but did not include the new
theme files or TodayHero, so targeted source reads covered those gaps. Findings
below describe implementation structure, not a completed rendered visual audit.
The shared Claude artifact could not be opened through web retrieval. BrowserAct
could report its version but could not load its workflow because it could not
write its local log directory. No browser screenshots or runtime tests were
performed for this planning review. Inspect the rendered baseline before making
final spacing/composition decisions during implementation.

The checked-in home visuals are principally SVG/CSS/component treatments:
colored room tiles, the existing decorative CompanionFace, and Desk's paper,
sticky-note and envelope-like cards. Preserve those implementations. If the
shared artifact contains additional artwork beyond the checked-in version,
identify its exact source before substituting or creating any asset.

## What Claude already covered

| Area | Existing work | Remaining work |
| --- | --- | --- |
| Appearance | Three styles, light/dark/system, old-choice migration, style previews | Carry the visual rules into feature pages; preserve switching behavior |
| Navigation | Five rooms, More, desktop rail/dock/tabs, phone dock | Clearer relationships to secondary pages; letter-specific badge and destination |
| Today | Separate Rooms, Companion and Desk compositions | Use as the reference; only shared-component extraction if needed |
| Study conversation | Study-colored mode pill, soft reply surfaces | Reduce competing header/setup rows; subject cards; restrained drill progress |
| Notebook | Real editor, browsing, recovery, study panel, empty-page prompt | Field styling, Notes-colored presentation, hierarchy and clearer entry points |
| Write | Date, generous writing area, Focus, paper letter reader | Extend each style's visual language; expose incoming letters clearly |
| Practice | Correct page title and five existing activity cards | Activities before subject selection; style-specific visuals and setup continuity |
| Settings | Assistant/Learning/Connections/Data groups and deep-link reveal | Groups currently start expanded; simplify grouping and initial view |

## Recommended approach

Extend the existing shared feature components with style-specific presentation.
Keep one set of routes, data, actions and draft ownership. Vary composition where
it contributes to the three identities, especially entry pages and empty states.

Merely recoloring the old screens would leave the dense hierarchy intact.
Building three independent versions of every feature would create unnecessary
behavior drift. Shared behavior with deliberate visual variants fits the current
appearance system and preserves the work already built.

### Visual rules

| Style | Carry forward | Example on a remaining page |
| --- | --- | --- |
| Rooms | Confident room-color blocks, recognizable icons, generous cards | Study subjects as readable Study-colored cards with one next step |
| Companion | Existing face, rounded choice surfaces, conversational prompts, breathing space | A small face beside the Practice introduction, with a few clear activity choices |
| Desk | Existing paper/card language, tabs, restrained handwriting and tactile details | Notebook index as paper covers; Write as a letter on the desk |

Keep room colors semantically consistent in every style. Derive surfaces and
illustration colors from existing tokens. Any illustration parts that need a
new semantic token should be reviewed explicitly rather than adding arbitrary
page-local hex values.

Use the larger visual moment at a room entrance or empty state. Shrink it or
remove it once the owner is reading, writing or answering a question. Keep
reading text and editable content upright and easy to scan; handwriting belongs
in short headings/annotations, not long passages or code. Limit decorative
rotation to nonessential card details with enough space to avoid overlap.

## Changes I recommend to the handoff

1. **Use one dominant action, rather than hiding every other action.** Mode
   choices, subject context, search and essential navigation remain discoverable.
   Setup, width, role and occasional actions can move into the overflow menu.
   Stop reply, End drill, error recovery, save/conflict state and cost-required
   decisions must remain reachable in context.
2. **Bring the deeper screens along.** Apply the shared header, form, empty-state
   and room rules to interview/DSA/project setup, workshops, labs, Material and
   Decisions. These get a focused consistency pass, not a rebuild of their engines.
3. **Group Notes and Saved reading through navigation first.** Notebook becomes
   the natural entrance, with “Make notes from material” and “Saved reading.”
   Preserve their existing routes, readers, drafts and data representations;
   do not merge their storage or remount an unfinished editing/generation flow.
4. **Treat Write's badge as incoming mail.** The existing hook returns a combined
   Inbox count even though it loads letter unread counts separately. Expose the
   letter-only count for Write; keep other Inbox items separate. Provide a clear
   “Read letters” destination so the badge does not lead only to a blank composer.
5. **Keep money and recovery understandable.** Advanced can contain provider and
   connection configuration, but current spending limits/status and actionable
   “fix setup” links should remain findable when a task is blocked.
6. **Make progress and moods factual.** DrillBar already has server position,
   total and lifecycle state. A small ring accompanies “Question n of m”; it is
   session position, not a mastery score. Companion thinking/finished expressions
   reflect real UI events and remain decorative, without blocking work.

## Proposed delivery order

### 1. Establish the continuation rules and baseline

- Capture current Today, Study, Notebook, Write, Practice and Settings in all
  three styles at desktop and phone widths, using isolated demo data.
- Record the three-style direction in `DESIGN.md`. It still documents the old
  eight-theme system in several places and needs reconciliation with runtime.
- Reuse existing Button, Field, Dialog, Icon, notices and tokens. Extract only
  the small recurring presentation pieces actually needed: room heading/visual,
  entry card, decorative empty-state treatment and occasional-actions disclosure.
- Inspect shell interaction at intermediate widths as well as 390 and 1440 px:
  dock overlap, top-tab fit, expanded More, keyboard and safe-area behavior.

Result: a stable vocabulary for the feature work, retaining the current home.

### 2. Study entrance and conversation

Primary files: `WorkspaceView.tsx`, `ConversationView.tsx`, `DrillBar.tsx` and
their existing layout/style modules.

- Title the index “Study”; use “subject” and “conversation” in owner-facing copy.
- Give each subject a large card with its title and saved next step when one is
  available. Do not invent progress or imply that unavailable bookmarks mean
  the subject has never been studied. Load bookmark details for the visible set
  without blocking navigation or fetching every subject at once.
- Offer “New subject” as the index's creation action; keep search and pagination.
- Simplify the subject header: identity and current conversation first, quieter
  Material / Practice / Workshops / Decisions navigation beneath it.
- Consolidate role, conversation settings, new conversation, Focus, material
  beside and reading width into one accessible occasional-actions surface where
  appropriate. Preserve the Focus exit and mounted streams/drafts.
- Keep Explain / Hint / Drill modes visible. Add real drill-position feedback
  without introducing another competing toolbar or duplicating the drill fetch.

Visual outcome: Rooms has a colored subject collection; Companion has a welcoming
subject/continue choice; Desk has subject cards/tabs. The actual conversation
stays calm in every style.

### 3. Notebook, generated notes and Saved reading

Primary files: `NotebookView.tsx`, `notebooks.css`, `NotesView.tsx`,
`LibraryView.tsx` and their existing child surfaces.

- Use the Notes room tokens consistently; repair the search and subject fields
  using the existing Field styling rather than a notebook-only control system.
- Make “New page” the clear creation action; move notebook/section management
  and conversion tools to secondary locations while keeping page browsing visible.
- Add labeled entrances to “Make notes from material” and “Saved reading,”
  preserving subject context wherever the existing route contract supports it.
- Give the empty/index surface the chosen style's small visual treatment.
  Keep illustrations out of the writing area once a page is open.
- Preserve recoverable drafts without showing page-id fragments as their names.
  Retain save/conflict notices, reviewed assistant proposals and export behavior.
- Check authored ink/highlight colors against explicit app mode: some current
  notebook color rules follow OS dark mode instead of the selected app mode.

Visual outcome: a coherent place for keeping, making and reading notes, with
distinct tasks still understandable.

### 4. Write and incoming letters

Primary files: `WriteView.tsx`, `LetterView.tsx`, `LettersInbox.tsx`,
`letters.css`, `WorkspaceShell.tsx` and the existing unread-count hook.

- Preserve the current generous composer, letter typography, date and Focus.
- Add room/style details at the edges: Rooms' Write-colored identity, Companion's
  small welcoming motif before writing, Desk's existing envelope/paper language.
- Add letter-only unread indication to Write and a clear link to incoming
  letters. Reuse the current unread endpoint/change event instead of adding
  independent polling in navigation.
- Carry the style into the reader and correspondent list without making the
  letter body itself busy. Preserve wrap/reopen and proposal confirmations.

Visual outcome: a comfortable correspondence space rather than another form.

### 5. Practice and activity continuity

Primary files: `LearnView.tsx`, activity styling and the existing activity setup
views for interview, DSA, projects, labs and workshops.

- Show five illustrated/icon-led activity choices first: Mock interview, DSA,
  Project task, Scenario labs and Workshop.
- After choosing one, request the subject when needed. Respect a valid subject
  already supplied by a deep link; preserve “Back to activities” and the choice.
- Keep the existing map and active project-session continuation accessible in a
  quieter appropriate section; do not remove them when the upfront picker goes.
- Opening a card only chooses/navigation-prepares an activity. Existing explicit
  session/generation controls still start work.
- Give setup pages the same room heading, field and disclosure hierarchy.
  Keep active editors, experiment controls and running-session stop actions
  practical; no large decoration in their working areas.

Visual outcome: inviting choices at entry, focused tools inside each activity.

### 6. Settings and secondary-page consistency

Primary files: `SettingsView.tsx`, shared notices/empty states, and selected
Inbox, Talk and Me presentation modules.

- Propose a short initial Settings view: “Look & feel,” “Replies & voice,”
  “Daily help,” “Your data,” and collapsed “Advanced.”
- Put model/provider configuration, integrations and developer/editor setup in
  Advanced. Retain task-linked access to spending and connection failures.
- Preserve existing settings anchors. A deep link must open all containing
  disclosures before focusing the destination; reorganizing must not break this.
- Keep data deletion, sharing controls and recovery clear rather than burying
  them for visual simplicity.
- Apply shared typography, room details, one-line empty prompts and field/menu
  patterns to Inbox, Talk and Me. Keep these pages' established purposes and flows.
- Add Companion's thinking/finished expressions only after the shared page work
  is stable. Respect reduced motion and keep the SVG aria-hidden.

Result: the style continues beyond the five primary entrances without turning
every utility screen into a new illustration project.

## Acceptance and review points

After approval, start with Study as the first complete vertical slice: index,
conversation, menu and drill state across all three styles. Review its rendered
results before using its shared patterns on the remaining pages. Continue with
Notebook, Write, Practice, then Settings/secondary consistency.

For every slice:

- Verify all three styles in light and dark at 390 and 1440 px; add a tablet/
  intermediate-width sample and test open menus/docks with long labels.
- Exercise populated, empty, loading and error states, keyboard focus, reduced
  motion, explicit mode switching, navigation/back and existing deep links.
- Check focus-mode transitions, in-progress replies, unsent writing, notebook
  save/conflict recovery, active activities and incoming-letter badge updates
  where affected. Drafts must survive style changes and opening menus.
- Run frontend typecheck, Vitest and production build, plus contrast checks.
  Add targeted interaction coverage for changed navigation/menu/state behavior;
  no backend feature work or paid model evaluations are needed.
- Record screenshots, checks and any remaining limitations. A passing build
  alone is not visual acceptance.

The owner approved this direction and delivery order in chat on 2026-11-17, then supplied the three Today screenshots as the exact visual reference. All three styles remain selectable.
