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

Primary areas, in rail order: **Today**, **Workspaces** (each workspace listed beneath), **Library**, **Me**, **Inbox**, **Settings**. A workspace has three subviews: **Conversation**, **Material**, **Practice**. On wide screens Material sits beside Conversation (Task 19). URLs are stable paths (`/workspaces/{id}/threads/{thread}`, `/library/notes/{id}`), so refresh and back/forward restore the view.

First run (About me `onboarded_at` is null) opens onboarding before anything else; it can be skipped and resumed from Me. Off loopback, an unauthenticated session shows only the login page.

## Token ownership

`web/src/styles.css` owns runtime values; this file mirrors them. `--paper`, `--surface`, `--text`, `--muted`, `--line`, `--primary`, `--primary-hover`, `--selected`, `--danger`. Muted text is darkened from Chatty's `#626c56` to `#5c6650` so 12px captions keep 4.5:1 on ivory. Review-mark colours (Task 19) always pair with an icon and a text label.

## Layout and widths

- **1440 / 1280:** 248px rail, thread column 232px, conversation centred at 760px max line length.
- **768:** below 1100px the rail narrows to 216px and the thread list becomes a horizontal strip above the conversation, so the conversation keeps its width.
- **360:** the rail becomes a top bar with a menu button that opens navigation in a modal sheet. Every control keeps a 44px target. Usable, not optimised (phone companion is V2).

The conversation owns its own scroll; the composer stays outside it and grows to 160px.

## States

Every async view has explicit **loading**, **empty** (names a first useful action), **error** (says what still works, offers Retry), and for replies **streaming**, **stopped**, and **failed**. Copy is plain and neutral; no guilt, streaks, or scores.

- A failed send keeps the draft in the composer and says why. Nothing is resent automatically.
- A dropped reply connection reconnects from the last sequence it saw; it never reposts the message. After three failed reconnects it shows a Reconnect button.
- Provider unavailable or budget exhausted: the composer explains that replies are paused and lists what still works (library, notes, Today, practice), with a link to Settings.
- Tool activity shows as one compact line per call ("Searching your sources…"), never private reasoning.

## Accessibility

Keyboard reaches everything in DOM order; visible 2px focus ring. Landmarks: `nav` rail, `main` content, one `h1` per view. Streaming text lives in an `aria-live="polite"` region that announces completion, not every token. Reduced motion removes animation. Forced colours restores borders. Voice input uses the browser's speech recognition where available and is hidden otherwise. Review marks are focusable; each mark's message is its accessible description and shows on hover or focus.

Evidence labels say only what was observed: Self-reported, Work submitted · not run, Reviewed against a rubric. Nothing is called tested or mastered, completions are not evidence, and there are no streaks. Missed work is offered as smaller / not today / drop in neutral words. Personal goals, practices, to-dos, and reflections show only in Today and Me, never in a workspace's Practice or Material.

Stored HTML (study guides, imported notes, polished versions) is only ever shown in an `<iframe sandbox="">` loading the server's inert view route (or `srcDoc` for a polished preview). It is never mounted as app markup; text is extracted with `DOMParser`, which runs nothing.

## Canonical components

- `web/src/api/`: `client.ts` typed routes, `contracts.ts` shared types, `errors.ts` ApiError, `stream.ts` turn-event reader (from workstream A), `fake.ts` in-memory API for tests and `VITE_FAKE_API=1`.
- `web/src/router.ts`: small path router.
- FastAPI's bare 404 (an address that isn't an API route) becomes `ApiError` code `route_missing`; readers treat it like `not_found`. Views no longer carry "not installed yet" states: every route the web app calls exists on main.
- `web/src/features/`: `auth`, `workspaces` (shell and rail), `conversation` (`useTurns` owns send/stream/stop/reconnect), `settings`, `me` (onboarding), `inbox`, `today`, `library` (browser, reader, editor, studio), `review` (marks and review panel), `sources` (sources list and material references), `today` (plan per workspace, commission/recall/resume/catch-up cards, local-date and reminder-notification hooks), `practice` (attempts, feedback, repairs), `me` (About me, personal goals and practices, routine and reminder settings, reflections, weekly check-in).
- `web/src/ui/`: Button, Icon, Dialog, Notice primitives.
