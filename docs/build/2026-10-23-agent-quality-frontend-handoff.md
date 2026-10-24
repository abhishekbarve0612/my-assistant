# Agent quality: what the frontend can now show

Date: 2026-10-23
From: the backend agent (Anthropic), after the agent pipeline quality review.
For: Codex, who owns the web UI.
Backend commits: agent-quality branch, phases 1 to 5 (see docs/release/agent-quality-evidence.md).

Everything below already works through the API and in chat. None of it needs a UI to be
usable, so take what fits and skip what doesn't. The backend does not touch `web/`.

## 1. The owner's name (Settings)

- `GET /settings` now returns `name` (empty string when unset).
- `PATCH /settings` accepts `name` (at most 40 characters; `""` clears it).
- Chat replies use it ("The owner is called ..."). A single text field in Settings is enough.

## 2. Study is the default thread role

- `ThreadRole` gains `"study"`: tutor and coach in one, the everyday role in a learning
  workspace. `POST /workspaces/{id}/threads` defaults `role` to `"study"`.
- Tutor, coach, interviewer and thinking partner remain for explicit picks. Suggested label:
  "Study" with the hint "Explains, plans and checks in, in one conversation".

## 3. Memory proposals (the assistant proposes, the owner confirms)

The assistant no longer writes memory silently. It proposes, from chat (`propose_memory`) or at
the end of a study session (from the session bookmark).

- `GET /memory-proposals` returns `{items: [...]}`, each item:
  `{id, workspace_id, kind, text, personal, origin: "conversation"|"session", thread_id, state, created_at}`.
- `POST /memory-proposals/{id}/accept` with `{request_id, text?}`: `text` lets the owner reword
  it before it is remembered. Returns the memory record.
- `POST /memory-proposals/{id}/dismiss` with `{request_id}`.
- A chat "yes" also accepts (the assistant calls `accept_suggestion`), so a card should refresh
  after a turn completes.

Suggested UI: a small "Remember this?" chip under the reply that proposed it (match on
`thread_id`), plus a list in the Memory page. Personal proposals (`personal: true`) belong to Me only.

## 4. What a reply changed (reminders, proposals, saved notes)

- Each message in `GET /threads/{id}/messages` now has `actions: [string]`: one line for each
  tool that changed something, for example `"Set a reminder: Revise BFS (id ..., at Fri 23 Oct, 19:00)"`.
- Live turns already stream `tool_activity` events; `actions` is the same information after reload.

Suggested UI: quiet chips under the assistant message. A reminder chip can link to `/today`.

## 5. Replies that hit a limit

- A turn can complete with `limited_by`: `rounds`, `tool_calls`, `time`, `budget`, or the new
  `length` (cut off twice by the output limit).
- When the reply already has text, the backend no longer appends a canned sentence. Show a
  small muted chip instead, for example "Stopped early: step limit" or "Cut short: length".
  A reply with no text still carries a one-line explanation.
- Output room now follows the detail setting (brief 1.5k, balanced 3k, deep 6k tokens), and a
  cut-off reply is continued once automatically, so `length` should be rare.

## 6. About me from the Me conversation

- The Me (mentor) thread now gets to know the owner in conversation and proposes About me
  fields with `propose_about_me`. These are ordinary About me proposals: they already show in
  `GET /profile` `proposals` and use the existing accept and dismiss routes.
- The separate onboarding endpoints (`/onboarding/turns`) still work. When convenient, the
  first-run flow can simply open the Me thread instead of a separate onboarding screen.

## 7. Evening summary and weekly check-in notes

- `GET /evening-summary` now includes `note`: a few sentences in the assistant's words, or
  `null` (demo mode, or before the note is written, usually within a minute).
- Weekly check-ins include `note` the same way.
- Show the note above the structured lists when present; the lists stay the record.

## Not changed

No route was removed or renamed. Existing fields keep their meaning.

## 8. Search by meaning (added later the same day)

- Search (`GET /workspaces/{id}/search`) now also ranks by meaning when a local embedding
  model is pulled (`nomic-embed-text`). Same request and response; results may now include
  sections that share no words with the query. Exact title matches still come first.
- `GET /search/meaning` returns `{model, indexed, pending}` (`model` is null when off). A
  quiet line in Settings or Library ("Search by meaning: 412 of 430 ready") is enough.

## 9. Telegram (added later the same day)

- `GET /telegram` returns `{configured, linked, username, linked_at}`.
- `POST /telegram/link-code` returns `{code, expires_at, send}` (409 when no bot token is set);
  the owner sends `send` (for example `/start ABCD2345`) to their bot within ten minutes.
- `POST /telegram/unlink` with `{request_id}`.
- Suggested UI: a Telegram row in Settings showing linked or not, a "Link Telegram" button that
  shows the `/start` line to copy, and Unlink. Hidden or explained when `configured` is false.
- Since 2026-10-24 a linked chat also gets the morning plan (after the morning prompt) and the
  evening summary with its note, once a day each, never in quiet hours. No new routes; a line
  under the Telegram row ("Morning plan and evening summary arrive here too") is enough.

## 10. Scenario labs (added 2026-10-24)

Interactive what-if pages for system design and DSA. Every number is computed by the backend
from known formulas or a simulation (`src/assistant/labs/catalog.py`), never by a model.
Ten labs: `server-pool` (M/M/c queueing), `cache`, `quorum`, `kafka-partitions`, `hashmap`
(Java's sizing rule), `token-bucket` (simulated request by request), and since later on
2026-10-24 `consistent-hashing`, `cache-eviction` (LRU/LFU/FIFO on one seeded stream),
`btree-index` and `retries`. Topics now include "databases"; group by `topic`, not by a
fixed list. Units include "B", "KB" and "MB".

- `GET /labs` returns `{items: [lab]}`; `GET /labs/{id}` returns one lab:
  `{id, title, topic, summary, assumptions: [str], params: [{key, label, minimum, maximum,
  default, step, unit, help, integer}], presets: {name: {key: value}}, predictable: [key]}`.
  A preset lists only the settings it changes; apply it over the defaults.
- `POST /labs/{id}/run` with `{params: {key: number}, workspace_id?, prediction?: {output,
  value}, request_id}` returns the run: `{id, lab_id, title, workspace_id, params, outputs:
  [{key, label, value, unit, note}], verdicts: [str], prediction, table, created_at}`.
  An output `value` can be a number, `true`/`false`, or `null` (for example the wait in an
  overloaded pool, with `note` "grows without limit"). Out-of-range settings return 422.
- `prediction` is the owner's guess of one output before running (a number, or true/false for
  yes/no outputs). The run's `prediction` is `{output, label, value, actual, verdict:
  "right"|"close"|"off", attempt_id}`. With a `workspace_id` it is also kept as a practice
  attempt with rule feedback, so it shows wherever attempts do.
- `GET /labs/runs?lab_id=&limit=` lists past runs, newest first.
- `table` is the plain-text version of a run (settings, results, verdicts): show it for a
  static or copyable view.
- Chat can run a lab too (`run_lab` tool, in Study, Tutor, Coach and Thinking partner); the
  reply quotes its numbers. A link from such a reply to the lab page would fit.

Suggested UI: a Labs page listing the six labs by topic; a lab page with one slider per
param (min, max, step, unit), preset chips, the assumptions in a quiet note, an optional
"Predict first" step (pick one of `predictable`, enter a guess, then run), the outputs as
stat tiles, and the verdicts as sentences below. Run on release of a slider (each run is
stored), not on every drag step.

## 11. Study guides written in sections (added 2026-10-24)

- `POST /workspaces/{id}/study-guides` is unchanged. A new guide is now planned as an outline
  and written one section at a time, each from the material that matches it, so guides are
  longer and better sourced. Revisions, research briefs and no-rush guides stay one call.
- The finished job's `result` gains `sections` (how many) beside `note_id`, `href` and
  `citations`. It takes longer than before (one model call per section, usually a few
  minutes), so a "Writing your guide…" state on the job is worth showing.
- Chat can start one with the new `start_study_guide` tool; the turn's `actions` line reads
  "Started a study guide: …" and the guide appears in the library when the job finishes.
- A new guide then proposes three to five recall questions from itself (the finished job's
  `result.recall_job_id` is that job). They are ordinary proposed recall items with origin
  `{kind: "study_guide", id, revision, location_id}`, so the existing accept and dismiss flow
  shows them; a "Questions from this guide" prompt on the guide page would fit.
