---
version: v1
name: Assistant
description: A calm ivory and sage study desk for learning, coaching, and the owner's own routine.
colors:
  background: "#f7f7f0"
  surface: "#fffefa"
  text: "#273126"
  muted: "#5c6650"
  line: "#dfe4d6"
  primary: "#687d3d"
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

## Direction

The client is adapted from Chatty's approved ivory-and-sage notebook (Chatty `DESIGN.md`, 2026-10-16) and keeps its palette, type, Button/Icon/Dialog primitives, focus ring, and honest spending labels. Chatty's character portraits, fictional asides, stickers, and fading-transcript framing are dropped: this is a private working tool, so it reads as a quiet study desk rather than a scrapbook. No raster paper textures; surfaces are flat ivory with hairline sage rules.

Two sides share one memory: **Learning** (Workspaces, Library, Practice) and **Me** (About me, routine, reflections). Today shows both together. Personal items never appear inside a workspace's learning views.

## Information architecture

Primary areas include **Today**, **Inbox**, **Library**, **Interview**, **Me**, **Workspaces**, and **Settings**. A workspace has five subviews: **Conversation**, **Material**, **Practice**, **Workshops**, and **Decisions**. On wide screens Material can sit beside Conversation. Workspace tabs wrap at narrow widths. URLs are stable paths (`/workspaces/{id}/threads/{thread}`, `/library/notes/{id}`), so refresh and back/forward restore the view.

First run (About me `onboarded_at` is null) opens onboarding before anything else; it can be skipped and resumed from Me. Off loopback, an unauthenticated session shows only the login page.

## Token ownership

`web/src/styles.css` owns runtime values; this file mirrors them. `--paper`, `--surface`, `--text`, `--muted`, `--line`, `--primary`, `--primary-hover`, `--selected`, `--danger`. Muted text is darkened from Chatty's `#626c56` to `#5c6650` so 12px captions keep 4.5:1 on ivory. Review-mark colours (Task 19) always pair with an icon and a text label.

## Layout and widths

- **1440 / 1280:** 248px rail, thread column 232px, conversation centred at 760px max line length.
- **768:** below 1100px the rail narrows to 216px and the thread list becomes a horizontal strip above the conversation, so the conversation keeps its width.
- **360:** the rail becomes a top bar with a menu button that opens navigation in a modal sheet. Every control keeps a 44px target. Usable, not optimised (phone companion is V2).

The conversation owns its own scroll; the composer stays outside it and grows to 160px.

### Spacing and hierarchy refinement

Runtime spacing uses `--space-1` through `--space-6` in `web/src/styles.css`: 4, 8, 12, 16, 24, and 32px. Related labels and controls use 8–12px gaps, panel content uses 16–24px insets, and separate sections use 32px. Buttons retain a 44px minimum height with room between icon and label; long labels wrap inside their control. Text actions also keep a 44px target.

Today uses the full available row for resume cards, with a primary Continue action and visibly separated daily plans. An empty plan offers a direct conversation link when time is available. The library index stays quiet when empty; the main pane carries the reading prompt. Settings has section links and side-by-side preference choices on larger screens, stacking at phone widths. The library title remains visible on phones, and thread creation stacks its fields rather than squeezing them into a narrow row. These refinements preserve the palette, typography, routes, and domain behavior.

Thread creation is a native disclosure on phones, initially closed to leave room for conversation. Its fields remain mounted when collapsed, retaining the unfinished title and selected role. It opens on entering desktop widths; the desktop form remains visible. Me has section shortcuts, a compact About me card with expandable profile details, and a separate routine-settings group. Work hours, routine entries, and goals are displayed as lists inside the profile. The Library toolbar provides the single **New note** entry point; the empty reader directs the owner to it.

Interview setup groups topic/level and session preferences separately. When the server reports the interview sessions route is missing, the page shows one availability explanation and a retry action. Other loading failures leave setup accessible and show a contextual history error. Standard secondary action rows and compact forms use the shared 44px button height and 12px horizontal insets.

Session aim and parked-question inputs use the same 44px fields as the rest of the app. Parked questions and explanation preferences stay behind native disclosures with 44px summary targets. Expanded session controls scroll within a bounded panel so the composer remains reachable. Thinking partner shows a short explanation when selected; it helps weigh options while leaving the choice with the owner.

Workshop setup spans the page above the workshop list, giving the project brief and optional owner-written steps room to breathe. The list and current workshop sit side by side on larger screens and stack below 1000px. Submission fields, reviews, hints, and reference confirmation share the normal spacing and touch targets. The decision journal groups a new entry into the choice, assumptions, and follow-through; saved cards separate assumptions from the chosen option and outcome. Successful workshop creation and decision saving collapse setup and return keyboard focus to its summary. Failed requests keep setup open with the entered text. No review or submission is described as executed code.

## States

Model settings leads Settings with a saved-selection summary and a labeled native primary-model select. Save and Discard are explicit; an unsaved selection uses the shared draft recovery without applying itself to the server. Drafts with an obsolete saved-model base are not restored. The app confirms a save by reading the server setting back; uncertain saves require a reload before another mutation. Unavailable models remain visible but disabled, and missing readiness/pricing stays labeled as unreported. Demo mode stays visibly separate from the saved model override. The feature owns `features/settings/ModelSettings.tsx` and `model-settings.css`, reusing existing form, button, notice, draft, and spacing/color tokens. Backend assignment scope is grounded in `docs/build/2026-10-23-backend-reply-to-codex.md`; detailed catalog response compatibility remains to be verified after the backend sync.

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

Keyboard reaches everything in DOM order; visible 2px focus ring. Landmarks: `nav` rail, `main` content, one `h1` per view. Streaming text lives in an `aria-live="polite"` region that announces completion, not every token. Reduced motion removes animation. Forced colours restores borders. Voice input uses the browser's speech recognition where available and is hidden otherwise. Review marks are focusable; each mark's message is its accessible description and shows on hover or focus.

Evidence labels say only what was observed: Self-reported, Work submitted · not run, Reviewed against a rubric. Nothing is called tested or mastered, completions are not evidence, and there are no streaks. Missed work is offered as smaller / not today / drop in neutral words. Personal goals, practices, to-dos, and reflections show only in Today and Me, never in a workspace's Practice or Material.

Stored HTML (study guides, imported notes, polished versions) is only ever shown in an `<iframe sandbox="">` loading the server's inert view route (or `srcDoc` for a polished preview). It is never mounted as app markup; text is extracted with `DOMParser`, which runs nothing.

## Canonical components

- `web/src/api/`: `client.ts` typed routes, `contracts.ts` shared types, `errors.ts` ApiError, `stream.ts` turn-event reader (from workstream A), `fake.ts` in-memory API for tests and `VITE_FAKE_API=1`.
- `web/src/router.ts`: small path router.
- FastAPI's bare 404 (an address that isn't an API route) becomes `ApiError` code `route_missing`; readers treat it like `not_found`. Views no longer carry "not installed yet" states: every route the web app calls exists on main.
- `web/src/features/`: `auth`, `workspaces` (shell and rail), `conversation` (`useTurns` owns send/stream/stop/reconnect), `settings`, `me` (onboarding), `inbox`, `today`, `library` (browser, reader, editor, studio), `review` (marks and review panel), `sources` (sources list and material references), `today` (plan per workspace, commission/recall/resume/catch-up cards, local-date and reminder-notification hooks), `practice` (attempts, feedback, repairs), `me` (About me, personal goals and practices, routine and reminder settings, reflections, weekly check-in).
- `web/src/ui/`: Button, Icon, Dialog, Notice primitives. Button defaults to `type="button"`; intentional form submission requires `type="submit"`.
