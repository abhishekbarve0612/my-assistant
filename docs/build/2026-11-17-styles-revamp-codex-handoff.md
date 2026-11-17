# Styles revamp: handoff for Codex

Date: 2026-11-17. Owner asked for the app to feel less like a "big reference book" or AutoCAD and more colorful, a bit playful but mature, with the machinery hidden. Mockups: https://claude.ai/artifact/SjuTRTgCC8kKJnTixyrmms (A Rooms, B Companion, C Desk).

## What is already built (on main)

- **Three styles replace the eight old color themes.** `web/src/theme/appearance.ts` exports `STYLES` (`rooms`, `companion`, `desk`); the choice is saved as `{style, mode}` and applied as `html[data-skin="<style>"]` plus `data-mode` light/dark. Old saved themes open in Rooms. The old per-theme layout rules were deleted on purpose: the owner said not to keep them.
- **Tokens** (`web/src/theme/tokens.css`): the base block is Rooms; `[data-skin="companion"]` and `[data-skin="desk"]` override it, each with a dark block. Every style also defines room colors:
  `--room-{today,study,write,notes,practice}` (tile), `-ink` (text on tile), `-strong` (filled hero), `-on-strong` (text on hero). `contrast.test.ts` checks all of them in both modes. Desk adds `--font-hand` (Kalam). Companion adds `--companion-face/-leaf/-cheek`.
- **Rooms menu** (`WorkspaceShell.tsx`): five rooms (Today, Study, Write, Notebook, Practice) and a **More** toggle for Talk, Inbox, Notes, Library, Interview, DSA, Projects and Me. `roomOf(area)` maps every route to a room; `.app[data-room]` tints the top of each page in its room color. Workspaces are no longer listed in the menu; they live in Study.
- **Shells** (`web/src/theme/styles-shell.css`): Rooms is a side rail of colored room tiles; Companion is a floating dock at the bottom; Desk is paper tabs across the top. On phones every style shows the rooms as a bottom dock, and More stays in the menu sheet.
- **Today** (`features/today/TodayHero.tsx`, `theme/styles-today.css`): one "pick up where you left off" card (newest bookmark), the ask box, and the rooms, drawn three ways (tiles / friendly face and choices / desk cards). The older Today sections follow under "The rest of your day".
- **Study conversation**: mode chips are one pill in the Study color; replies are soft cards.
- **Appearance dialog**: three live style previews plus light/dark/system.

## What Codex should do next (in this order)

Rules for every item: use the room tokens, not new hex colors; check both modes and all three styles at 390 px and 1440 px; keep tests green (`npm run typecheck`, `npx vitest run`); hide technical words from the main view (workspace → subject where the owner sees it, thread → conversation, no ids, no "tier"); one main action per screen, everything else behind a "⋯" menu; respect `prefers-reduced-motion`.

1. **Study room header.** In `WorkspaceView`/`ConversationView`, move Tutor role select, Thread settings, New thread, Focus and the Wide/Reading width control into one "⋯" menu. Keep Conversation as the main view and put Material, Practice, Workshops and Decisions into a quieter second row or the same menu. Add a small progress ring when a Drill is running (the drill engine knows question n of m).
2. **Study index** (`/workspaces`, `WorkspacesIndex`): show each subject as a big Study-colored card with its next step from the bookmark, instead of a list. Title the page "Study".
3. **Notebook room**: give `/notebooks` the Notes room color; fix its unstyled search box and workspace picker, make "New page" a real button. Fold `/notes` ("make notes from material") in as a "Make notes from material" action inside Notebook, and Library as "Saved reading". Keep the old routes working.
4. **Write room**: paper look for `/write` and letters (Desk already suits it); show the Inbox count of new letters on the Write room in the menu instead of only under More.
5. **Practice room** (`/learn`, `LearnView`): it now carries the title Practice. Turn it into one page of colored cards (Mock interview, DSA, Project task, Scenario labs, Workshop) without the workspace picker up front: ask for the subject only after a card is picked.
6. **Settings**: group into a few friendly sections with plain names; keep model/spending/connection details under an "Advanced" disclosure.
7. **Empty states and copy**: give empty screens one friendly line with a little character (Desk: handwritten note; Companion: the face; Rooms: a room-colored icon).
8. **Companion face moods**: `CompanionFace` could show a thinking face while a reply streams and a happy face after a finished drill. Keep it decorative (`aria-hidden`).

Not for Codex: backend changes, the session recap and mistakes-to-warm-up items (Claude threads will build those).
