# Letters UI, round 2: Codex handoff

Date: 12 November 2026. Read with the first handoff (`docs/build/2026-11-12-codex-letters-ui.md`)
and the spec (`docs/superpowers/specs/2026-11-12-letters-design.md`, revision 2).

The first UI (Mac commit 64010da) works, and it follows the handoff closely. This note
covers three things:

- **A.** Fixes found while reviewing it against the backend.
- **B.** Ideas to make it feel like letters rather than a chat. Several come from the
  owner's `writer` project (a quiet novel-writing app, "Quill").
- **C.** The UI for step 2. The backend for it is now built on branch `claude/letters`.

The response shapes are in `web/src/api/__fixtures__/letters-contract.json`. It has been
regenerated, so the old keys now carry `detail` on every P.S. and `due: null` instead of
`"none"`. It also has new keys:

- `letter_step_two`;
- `use_study_session`, `use_experiment`, `use_experiment_goal_required`,
  `use_experiment_choose_goal`, `use_talk_it_through`;
- `goals`, `settings`, `settings_follow_ups_off`;
- `follow_up_writing`, `follow_up_letter`, `list_with_follow_up`.

Please build the contract tests for the new parts on it.

## A. Fixes (please do these first)

1. **The failure reason never shows.** `reply_error` is a **string** (or null), not an
   object. `LetterView` reads `.message` from it, so a failed letter shows no reason. Show
   the string as it is: it is written for him ("Not sent: today's limit is reached. Your
   letter is safe; retry after changing the limit.").
2. **Sleep on it is missing.** The handoff asked for a quiet toggle beside Send, and
   `sendLetter` never sends `sleep_on_it`. Add the toggle and pass it. Remember its last
   value per device in localStorage, wrapped in try/catch. The letter comes back with
   `reply_state: "held"` and `hold_until`. Show "Arrives in the morning, around 7:00" in
   his local time, not just "held". There's a fixture: `held_letter`.
3. **Letter chips link to a page that doesn't exist.** A `letter:xxxxxxxx` ref is an
   8-character prefix, so `/letters/<8 chars>` returns 404. Each model reply's `reading`
   now carries `targets`, a map from ref to the real record:

   ```json
   "targets": {
     "action:8261faec": {"kind": "action", "id": "8261faec46e8…"},
     "letter:721775c7": {"kind": "letter", "id": "721775c79645…"}
   }
   ```

   Kinds:

   - `letter`: link to `/letters/{id}`;
   - `action`: link to the task in Me, where personal todos show;
   - `habit`: link to the experiment in Me;
   - `thread`: link to that chat thread;
   - `day` / `debrief` (with `date`): link to that day's debrief, if a page shows it.

   A ref with no target, such as `bookmark:12`, stays plain text. Never build a link from
   the ref string itself.
4. **Demo letters show the signal buttons.** Hide Helped / Not that / Too harsh / Too soft
   on `wording: "demo"` and `"care"`. A care reply gets no signals, no P.S. and no
   signature.
5. **P.S. formatting.** The card shows a raw `due: "none"` and "null min". Show "today" or
   "tomorrow" only when `due` is set, and minutes only when they are above 0. After a
   next step is used, "View in Me" points to `#personal-goals`. Point it to wherever
   personal todos actually show in Me.
6. **Open the latest letter of his.** Every letter of his is collapsed by default. Keep
   older ones collapsed, but show the one the latest reply answers open (or its first
   four lines with "show all"). The reply reads oddly without what it answers.
7. **No paper.** Replies use plain `var(--surface)`. See B1.
8. **Cmd-Enter during a save is swallowed.** If he presses Cmd/Ctrl-Enter while a
   checkpoint save is in flight, nothing happens and nothing says so. Queue the send: when
   the save settles, send with that revision. Show "Sending…" right away.
9. **A leftover label.** The Me section's aria-label still says "Reflections".
10. **Code style.** Several components are written as dense one-line expressions, which
    are hard to review and change. Please run the formatter and split the long JSX
    conditionals into small named components (`ReplyPaper`, `ReadingFold`, `PsCard`,
    `LetterRow`).
11. **Tests.** There are only 4 composer tests. Please add the following, on the fixture:
    - **LetterView:** a reply with its reading and linked chips; each P.S. kind; failed
      with Retry; held with its time; care and demo wording; a follow-up; unread to read.
    - **LettersInbox:** the band renders when letters fail to load and Inbox still shows;
      Ongoing and Wrapped up; the badge.
12. **The Inbox badge** adds letters to the other Inbox counts. That's right; keep it.

## B. Making it feel like letters

Ideas, in order of value. The first three are the ones I'd do now.

1. **Paper from the writer project, not images.** `writer/src/lib/appearance.ts` defines
   each paper as just a page colour, an ink and an accent. `writer/src/app/globals.css`
   mixes everything else from those with `color-mix(in oklab, …)`: muted text, lines,
   the desk behind the page, and a soft page shadow. It is cleaner than texture images,
   and dark mode comes free. Suggested defaults:
   - **Light:** Old Paper, `#f3ead6` page, `#3a3025` ink, `#8a5a25` accent.
   - **Dark:** Midnight, `#16140f` page, `#e7e1d3` ink, `#c9a35f` accent.

   The Write page stays plain, as the spec says. Only replies get paper.
2. **Each correspondent has their own paper.** Pick one of the light papers by a stable
   hash of `correspondent_id`, for example Ivory, Sand, Sage, Sky, Lavender or Blush.
   Midnight or Graphite are the dark equivalents. Then the old teacher always writes on
   the same paper, and he can recognise who wrote before reading the signature. Keep the
   choice in the client; no backend change is needed. Show the same colour as a small
   swatch next to the signature in the Inbox row.
3. **Type for reading.** Use Literata for letters and the Write page. It is a serif made
   for long reading, and it is in `writer/public/fonts/*.woff2` (SIL Open Font License,
   so it can be bundled; add its licence file). Use Writer's measure and size: about 66
   characters per line (`max-width: 66ch`), 19px, line height 1.7. Use Inter or the app
   font for chrome.
4. **The date line, written as a letter would be:** "Thursday, 12 November, late
   evening". Use the parts of day the backend uses: early morning before 6, morning,
   afternoon from 12, evening from 17, late evening from 21.
5. **Draft safety, Writer's way.** Writer saves 400 ms after typing stops, *and* at once on
   `visibilitychange` (hidden) and `pagehide`, and before navigation. Add the immediate
   flush to Write and to the reply box, so closing the Mac window mid-sentence never
   loses the last words.
6. **Focus mode where nothing moves.** In Writer, entering focus doesn't shift the text;
   the page colour simply fills to the edges. Do the same: keep the text column fixed and
   fade the chrome. Use ⌘⇧F to enter and Escape to leave, like Writer.
7. **An "Aa" control** for text size (15–26), line spacing and line width (54, 66 or 78
   characters), shared by Write and the letter view. Keep it per device. Writer's
   `AppearancePopover.tsx` is the model.
8. **His letter as a quote.** Show it in his own type (not the correspondent's paper),
   indented with a thin rule, so the two voices are easy to tell apart.
9. **A quiet "new reply" arrival.** When a reply lands while the letter is open, fade it
   in under a hairline divider, rather than jumping the scroll. Mark it read only when it
   is actually displayed, as already asked.

## C. Step 2 UI (backend ready)

### C1. New P.S. cards

Every P.S. now has `detail` (an object, `{}` for most kinds).

| kind | card | action |
| --- | --- | --- |
| `talk_it_through` | The brief (`body`), shown so he can read it first | **Talk it through** → `use {request_id}` returns `result.brief` and `result.thread_id` (the Me thread). Open Talk with the brief in the composer, **unsent**. If the composer already holds text, offer **Copy** instead of replacing it |
| `study_session` | Topic (`title`), why (`body`), and the space name | **Start** → `use {request_id}` returns `{workspace_id, workspace_title, topic, mode}`. Open that space in Ask (`mode: "ask"`) or Drill (`"drill"`), with the topic filled in and not sent. A 404 means the space is gone: say "That space is gone" and keep the card |
| `experiment` | Title, action (`body`), "When: `detail.cue`", "On a bad day: `detail.smaller`" | **Try it** → `use {request_id, goal_id?}`. On 409 `goal_required`, `details.goals` lists his personal goals. Show a small picker and send again with `goal_id`. If the list is empty, say "Add a personal goal in Me first" and link there. The result is `experiment_id`, a **proposed** experiment that he still accepts in Me; link to it |

`GET /letters/goals` returns the same list as `{items: [{id, title}]}` if you'd rather
show the picker up front. Using any P.S. still never sends or wraps up the letter.

### C2. Follow-up letters

- The assistant may now write first, but only about a step he accepted, after it was
  due. That means at most one a day, between 09:00 and 20:00, from the same
  correspondent, in the same letter.
- A follow-up is a normal assistant message with `wording: "follow_up"`. Render it on the
  same paper with the signature, plus a small line above it: "Checking in about '{step}'".
  The step's title is in the earlier used P.S. of that letter, so take it from there.
- It has `reading` like a model reply, and it may carry a `keep_writing` P.S. Without a
  model it is a short template with no reading; show it the same way, without the
  reading fold.
- The letter moves back to **Ongoing** even if it was wrapped up. It counts as unread.
- Fixtures: `follow_up_writing`, `follow_up_letter`, `list_with_follow_up`. In the Inbox
  row, mark it with the excerpt as usual; "Checking in" in place of the time is enough.

### C3. Settings

Add a "Letters" group in Settings with `GET`/`PATCH /letters/settings`
(`{follow_ups, telegram}`, both on by default):

- "Let the assistant check in on steps you accepted (at most once a day)";
- "Tell me on Telegram when a letter arrives (the message never includes the letter)".
  Only show this one when Telegram is linked.

### C4. Telegram ping

The worker now sends one line to the linked chat when a reply or follow-up arrives and he
hasn't read it, for example "A letter from the old teacher is waiting in Inbox." No UI is
needed beyond the setting above.

## Contracts added in step 2 (all under `/api/v1`)

| Method and path | Body | Returns |
| --- | --- | --- |
| GET `/letters/settings` | | `{follow_ups, telegram}` |
| PATCH `/letters/settings` | `{follow_ups?, telegram?}` | `{follow_ups, telegram}` |
| GET `/letters/goals` | | `{items: [{id, title}]}` |
| POST `/letters/{id}/proposals/{pid}/use` | adds `goal_id?` | proposal; 409 `goal_required` with `details.goals` |

Changed shapes:

- message `reading.targets`;
- proposal `detail` and `due: null`;
- message `wording` may be `"follow_up"`.

## Still later (step 3)

- Read aloud on replies with one Kokoro voice per correspondent. The voice can follow the
  same stable hash as the paper.
- The Correspondents page, from `GET /letters/correspondents`. Show each correspondent's
  paper, letters and how they landed.
- A Mac global shortcut to Write.
