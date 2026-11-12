# Letters UI: Codex handoff

Date: 12 November 2026. Spec: `docs/superpowers/specs/2026-11-12-letters-design.md`
(revision 2; read "The experience", "Correspondents", "Where it lives" and "Look and
feel" first). The owner approved the build on 12 November and split the work: the backend
(data, reply pipeline, context pack, model call, routes, tests, live check) was built by
Claude on branch `claude/letters`. **The UI and UX are yours.** Decisions D1–D6 took the
spec's recommendations.

The real response shapes are in `web/src/api/__fixtures__/letters-contract.json`. They
were captured from the FastAPI app with a temporary database and a fake model: drafts,
send, writing/replied/failed/held/care letters, P.S. use and dismiss, signals,
wrap up, lists, the cast, and errors. Please build your contract tests on that file, as
for the debrief.

## What to build (step 1)

### 1. Write: the scratchpad (new top-level area `write`, route `/write`)

- **Navigation.** Add it to the main navigation (desktop and phone), close to Today.
- **Page.** The date at the top, written out like a letter ("Thursday, 12 November"), then
  one large plain text area: a comfortable serif, generous line height, no toolbar, no
  title field, no category, no mood. The Write page has no speech or voice features (the
  owner uses Wispr Flow, which types through the OS).
- **Keys.** Enter makes a new line. **Send** is a visible button, and Command/Ctrl-Enter
  also sends. A quiet **Sleep on it** toggle sits beside Send (the reply is written the
  next morning at 07:00 local).
- **Focus mode.** Hides app chrome, including the Mac wrapper's header, and has a
  discoverable exit.
- **Draft safety:**
  - Keep a local copy on every keystroke (localStorage, wrapped in try/catch).
  - Checkpoint to `PUT /letters/draft` with `{slot:"scratchpad", body, base_revision}`,
    debounced at about 1 s.
  - Show honest status: Saving…, Saved, Not saved (offline). Writing must keep working
    offline.
  - A `409 stale_revision` returns `details.draft` (the newer words). Never overwrite
    those silently: offer "Keep the newer version" or "Keep mine".
- **Send:**
  - Post `POST /letters {body, request_id, draft_revision, sleep_on_it}` with one stable
    `request_id` per send attempt. Reuse that ID on retry, because the server returns the
    same letter for it.
  - The server clears the draft only if it is still `draft_revision`, so words typed
    after Send survive. Mirror that locally: clear only the text that was sent.
  - If the response is lost, show "Check send", which re-posts with the same ID. Never
    create a second letter.
- **After Send.** The page clears for a new letter and shows "Letter sent · View", which
  links to the letter. Writing another letter while the first reply is pending is normal.

### 2. Inbox → Letters band

- **Placement.** A band at the **top of Inbox**, above suggestions and review items. Those
  items stay exactly as they are below it.
- **Data.** `GET /letters?view=ongoing|wrapped&limit&before` (cursor in `next`), and
  `GET /letters/unread-count` for the badge. The badge counts letters, not messages, and
  its count is independent of Inbox's existing counts. A failed letters fetch must not
  hide the rest of Inbox.
- **Row.** Subject, correspondent signature (`correspondent`), excerpt, a relative time,
  an unread dot, and the reply state:
  - `writing`: "Being written…";
  - `held`: "Arrives in the morning" (use `hold_until`);
  - `failed`: "Couldn't be written" and the Retry action.
- **Views.** Ongoing and Wrapped up tabs.

### 3. The letter view (route `/letters/:id`)

- **Layout.** His messages and the replies in order. Each reply is shown as a **letter on
  paper**:
  - a date line;
  - the body in plain paragraphs (render model text inertly: no HTML, keep line breaks);
  - the **signature** right-aligned ("— the old teacher");
  - under the signature, a small line: "written by your assistant · {model}".

  His own letter appears above each reply, quoted and collapsible. Borrow the paper
  texture and notebook feel from the chatty project (`chatty/web/public/assets/*paper*`,
  `chatty/docs/design/2026-10-16-chatty/notebook/`). Keep it calm in dark mode too.
- **Wording kinds:**
  - `wording: "care"`: plain styling, no signature, no P.S., and the resources stay
    visible.
  - `wording: "demo"`: a clear "Demo mode" label.
- **How I read your letter.** A folded section under each model reply showing `reading`:
  - about and underneath;
  - needs and what he asked for;
  - patterns, each with its `refs` shown as small chips. A `day:YYYY-MM-DD`,
    `action:xxxxxxxx` or `letter:xxxxxxxx` chip may link to the day, task or letter when
    an exact destination exists; otherwise show plain text;
  - what the records don't show, and `why` this correspondent was chosen.
- **Proposals (P.S. cards).** Shown after the signature, as "P.S." cards. Using one
  performs exactly one action, never sends a letter and never wraps it up.

  | kind | card | action |
  | --- | --- | --- |
  | `next_step` | title (editable), minutes, due | **Add to tomorrow/today** → `POST …/proposals/{id}/use {request_id, title}`; then link to the task in Me |
  | `small_plan` | items with checkboxes | **Add chosen** → `use {request_id, items:[i…]}` |
  | `cleaner_version` | the text beside his original | **Copy**; **Keep with letter** → `use {request_id}`. His original is never replaced |
  | `keep_writing` | the question | focuses the reply box with nothing prefilled |
  | `idea` | text only | no button |

  Every card also has **Not now**: `POST …/dismiss`. A used card shows its result; a
  dismissed card collapses.
- **Reply box** at the bottom:
  - Draft it to slot `reply:{letter_id}`, using the same draft rules as Write.
  - Send with `POST /letters/{id}/replies {body, request_id, draft_revision}`.
  - While `reply_state` is `writing`, he can keep drafting, but Send is disabled. A `409`
    means the earlier reply is still being written.
  - Returning to Write never opens an old letter's reply box.
- **Pending and failure states:**
  - poll `GET /letters/{id}` with bounded backoff while `writing`;
  - `failed` shows `reply_error` and **Retry** (`POST …/retry {request_id}`, explicit
    only);
  - **Stop** (`POST …/cancel`) while writing or held.
- **Read state.** On display, `POST /letters/{id}/read {seq: last assistant seq}`. A reply
  that arrives while the letter is open stays unread until it is displayed.
- **How it landed.** Four quiet taps under a reply: Helped / Not that / Too harsh / Too
  soft (`POST …/messages/{mid}/signal {kind}`). The current choice is the message's
  `signal`.
- **Actions menu:**
  - **Wrap up** (`POST …/wrap`), disabled while a reply is pending (409);
  - **Reopen** for wrapped letters;
  - **Edit subject** (`PATCH {subject}`);
  - **Keep this one to itself** (`PATCH {private:true}`; explain it in one line: "Later
    letters won't read this one");
  - **Delete**, through the existing deletion flow: `POST /deletions {target_kind:"letter"}`
    with its usual confirm.

### 4. Me → Reflections becomes Write (D1)

Replace the Reflections section in Me with a short card that links to Write: "Write a
letter. Whoever fits will write back." The mentor chat's own `save_reflection` tool stays;
only the page goes. There are no reflection rows on his Mac, so nothing needs migrating.

## Contracts (all under `/api/v1`, owner-scoped)

| Method and path | Body / query | Returns |
| --- | --- | --- |
| GET `/letters/draft?slot=` | slot `scratchpad` or `reply:{id}` | `{slot, body, revision, updated_at}` |
| PUT `/letters/draft` | `{slot?, body, base_revision?}` | draft; 409 `stale_revision` with `details.draft` |
| POST `/letters` | `{body, request_id, draft_revision?, sleep_on_it?}` | letter (201) |
| GET `/letters` | `view, limit, before` | `{items:[summary], next}` |
| GET `/letters/unread-count` | | `{count}` |
| GET `/letters/correspondents` | | `{items:[{id, signature, style, notices, state, letters, signals}]}` |
| GET `/letters/{id}` | | letter + `messages[]` (each with `reading`, `proposals[]`) |
| PATCH `/letters/{id}` | `{subject?, private?}` | letter |
| POST `/letters/{id}/replies` | `{body, request_id, draft_revision?}` | letter; 409 while writing or wrapped |
| POST `/letters/{id}/read` | `{seq}` | `{count}` |
| POST `/letters/{id}/retry` | `{request_id}` | letter |
| POST `/letters/{id}/cancel` | | letter |
| POST `/letters/{id}/wrap` and `/reopen` | `{request_id}` | letter |
| POST `/letters/{id}/proposals/{pid}/use` | `{request_id, items?, title?}` | proposal (`result.action_ids`) |
| POST `/letters/{id}/proposals/{pid}/dismiss` | | proposal |
| POST `/letters/{id}/messages/{mid}/signal` | `{kind}` | letter |

The summary fields are `id, subject, state (ongoing|wrapped), private, correspondent,
reply_state (idle|writing|held|failed), reply_error, hold_until, unread, read_seq, excerpt,
last_author, revision, created_at, last_message_at, wrapped_at`. Message `wording` is
`model|care|demo` (null on his own messages).

Mark every letter write as non-replayable in the transport, the way debrief writes are.
Recover lost responses by reading the letter back.

## Later steps (not now; the backend comes first)

- **Step 2:** Talk handoff, habit-experiment and study-session cards (kinds
  `talk_it_through`, `experiment`, `study_session` are in the schema, but the backend
  doesn't offer them yet); follow-up letters about accepted steps; the Telegram ping.
- **Step 3:**
  - Read aloud on replies, with one Kokoro voice per correspondent. The existing
    read-aloud can be used on a reply now, if that is trivial.
  - A Correspondents page (`GET /letters/correspondents` is already there).
  - A Mac global shortcut to Write.

## Checks for the UI

- **Typing:** typing and Wispr text survive navigation, restart and offline; a late send
  acknowledgement never erases newer words.
- **Send and the badge:** Command-Enter sends, Enter makes a new line; the Inbox badge is
  right when a reply arrives while the letter is open.
- **Model calls:** reading, opening, wrapping up and listing make no model calls (the
  backend guarantees this; don't add any).
- **Platforms:** a phone-width pass (360 px), dark mode, keyboard-only use, and Focus mode
  in the Mac app with no native header.
- **Mockups:** show mockups of Write, the letter view and the Inbox band to the owner
  before polishing, as the spec asks.
