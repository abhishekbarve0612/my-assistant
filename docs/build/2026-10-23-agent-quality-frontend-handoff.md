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

## 12. DSA practice partner (added 2026-10-24)

The owner names a LeetCode problem ("485", a link, or a name) and practises it with a tutor
(step by step) or an interviewer (judged as they go). Backend in `src/assistant/dsa/`; plan
at https://claude.ai/artifact/Y5GH2E8Y3D6ixW5CHLRZSo. Phone first: it is the side device
while he codes on another one. All routes are under `/api/v1`.

Opening a problem
- `POST /dsa/problems/open {ref}` always answers 200: `{found: true, cached, problem}` or
  `{found: false, failure: {reason, message, ways: [{way, text}], url, memory, suggestions}}`.
  `reason` is one of unreachable, not_found, premium, blocked, changed, too_large, limit, off.
  Show `message` as one line and `ways` as buttons in their order: `capture` (open `url` in
  Chrome and use the extension; a LeetCode page captured that way becomes a problem, and the
  capture response carries `dsa_problem_id`), `paste` (`POST /dsa/problems/paste {text,
  title?, number?, url?}`), `memory` (`POST /dsa/problems/memory {title, number?}`, after the
  owner confirms `failure.memory.title`), `retry`. `suggestions` are close names for a typo.
- `problem`: `{id, origin (leetcode|capture|paste|memory), number, slug, title, label,
  difficulty, premium, url, brief_state (pending|ready|no_model|rejected), statement,
  examples: [{input, output, explanation}], constraints: [str], tags, hints, similar:
  [{title, slug, difficulty}], starter: {java: code, ...}, budget}`.
- `budget`: `{size: {n, label, line}, fits, fits_steps, too_slow, too_slow_steps, usually,
  notes: [str], assumed: [str]}` (size and fits are null when no size line was found). Show
  it as a chip by the constraints: "n ≤ 10^5: aim for O(n log n) or faster; O(n^2) is 10^10
  steps". `assumed` explains superscripts restored from copied text.
- `GET /dsa/problems`, `GET /dsa/problems/{id}`, `POST /dsa/problems/{id}/brief` (retry the
  answer key after no_model or rejected).
- Hide `tags` and `hints` until the session ends; they give the pattern away.

Sessions
- `POST /dsa/sessions {workspace_id, problem_id, mode: tutor|interview, style: live|real,
  guidance: ask_first|direct, pen_paper, language: java|python3|cpp|javascript,
  timebox_minutes?, request_id}` returns the session; open its `thread_id` like any thread.
  Tutor threads have the new role `dsa_tutor`; interview threads are ordinary interviewer
  threads, with `interview` (the existing interview session: timer, pause, hint) included.
- Session: `{id, workspace_id, thread_id, problem, mode, style, guidance, pen_paper,
  language, state (active|ended), step, steps: [{number, key, title, state
  (current|done|skipped|open)}], events, cases: [{id, input, code_output, correct_output,
  why, result, actual}], flags: [{category, note, at, after_ordinal}], brief_state, brief
  (null until ended), recap_state (none|pending|ready|no_model|rejected), recap,
  interview?, interview_marks?, created_at, ended_at}`.
  `GET /dsa/sessions/{id}`, or `GET /dsa/threads/{thread_id}/session` from a thread.
- Step rail (tutor): eleven steps. Tap a done step to go back, or skip the current one:
  `POST /dsa/sessions/{id}/step {action: skip|back, step?}`. Pen and paper renames steps 7
  and 8.
- Notes box with the push-to-talk mic: `POST /dsa/sessions/{id}/notes {text}`. The tutor
  sees the latest notes, and judgements may quote them.
- Code and verdict: `POST /dsa/sessions/{id}/code {code?, verdict?: accepted|wrong_answer|
  time_limit|runtime_error|not_submitted, failing_input?}`. Hide the verdict picker in pen
  and paper.
- Suggested test case card: each `cases` entry with no `result` shows its input with a copy
  button (for LeetCode's custom testcase box), the outputs the assistant expects, and three
  buttons: It failed, It passed, Didn't try -> `POST /dsa/sessions/{id}/cases/{case_id}
  {result: failed|passed|not_tried, actual?}`. Say plainly that the assistant can be wrong.
- Flags (interview): live style flags arrive in `flags` as they happen; place each as a chip
  after the message at `after_ordinal`. `good_move` is a quiet OK chip. Real style flags stay
  hidden until the session ends, then show on a timeline in the feedback.
- `POST /dsa/sessions/{id}/end {request_id}`: ends it (and the interview, so its feedback is
  queued), reveals `brief`, and queues the recap.

Recap and looking back
- `recap`: `{facts: {steps, help: {strongest, hints, flags, needed_help}, hints, flags,
  cases, checks, marks, missed_key_points, verdict, minutes}, habits, marks: {solution,
  reasoning, explanation: {verdict (good|shaky|wrong|not_reached), note, quote}},
  marks_from (model|events), summary, found_alone, needed_help, next_time, recall_ids,
  problem}`. Show the three marks side by side, each with its quote. Without a model the
  marks come from what was judged during the session and `summary` is empty.
  `POST /dsa/sessions/{id}/recap` retries a no_model or rejected recap.
- Interview sessions also carry `interview_marks` once the interview feedback is scored:
  `{solution|reasoning|explanation: {score (1-4), verdict, scores: [...]}}`, grouped from the
  rubric (DSA practice interviews now also score `reasoning`).
- Recall questions from a recap are ordinary proposed recall items with origin
  `{kind: "dsa_session", id}`.
- `GET /dsa/log?limit=` lists sessions: `{session_id, thread_id, problem_id, label,
  difficulty, tags, mode, style, pen_paper, state, steps_reached, hints, strongest_hint,
  flags, verdict, marks, minutes, created_at}`. Filter by tag or difficulty on the client.
- `GET /dsa/habits` returns `{items: [{key, count, of, text}]}`, for example "skipped the
  constraints step in 3 of the last 6 sessions".
- `GET /dsa/revisits` returns at most one due re-solve for the Today card: `{id, problem_id,
  workspace_id, label, difficulty, due_on, interval_days, text}`; starting a session on that
  problem is the action. `?due=false` lists every waiting one;
  `POST /dsa/revisits/{id}/dismiss` drops one.

Chat
- In Study, Tutor and Coach threads, "let's do LeetCode 485" can use `open_problem` and
  `start_practice`; the reply then points to the new practice thread (`thread_id` in the
  tool result), so a link chip to it would fit.
- Activity lines in practice threads: "Step key points: done", "Hint: nudge", "Suggested a
  test case", "Judged reasoning", "Flag: jumped to code".

## 13. Daily debrief (added 2026-10-24)

Every morning the assistant reads yesterday's practice across every mode (interviews, DSA
sessions, note reviews, exercises, recall, labs, workshops) and writes a short debrief: what
went well, each line quoting the record it came from; up to three findings (repeats, weak
topics, things slipping); one improvement; and today's focus tasks, which go into the day
plan as suggestions. Backend in `src/assistant/debrief/`; plan at
https://claude.ai/artifact/CyDDd2ZNWzWMXebM515MdF. All routes are under `/api/v1`.

Today card (above the plan, mornings)
- `GET /debriefs/today` -> `{debrief: null | Debrief}`. Show nothing for null, and nothing
  while `state` is `writing` other than a quiet "Looking over yesterday…".
- Debrief: `{id, local_date, covers_date, revision, origin (schedule|owner), state
  (writing|ready|skipped|dismissed), wording (model|template), tone, counts: {records, items,
  sources}, went_well: [{id, ref, text, quote}], noticed: [{id, key, kind
  (repeat|weak|slipping), text, refs}], better: null | {key, text, refs}, tasks: [Task], note,
  reason, created_at, updated_at}`.
- Header: "Yesterday, looked over" with `counts.items` sessions and `counts.records` records
  ("Today so far" for `origin: owner`).
- Sections in this order, each a coloured mark like the note review marks: Went well (green,
  `went_well`), What I noticed (red for `repeat`, amber for `weak`, amber for `slipping`),
  Getting better (blue, `better`). `note` (a hard day) goes under the header in plain text.
  On the phone show the first strength and the first finding, with "Show all".
- Evidence drawer: tapping a line lists its `refs` (`went_well[].ref` is one ref; the others
  carry `refs`). Kinds and where they open: `interview_score` (interview feedback),
  `review_mark` (the note review), `dsa_event`/`dsa_session`/`dsa_recap` (the DSA recap; the
  id before ":" for dsa_recap), `exercise`, `recall_review`/`recall_item`, `misconception`,
  `workshop`, `lab_run`, `attempt_feedback`. For full rows use `GET /evidence` below.
- "That's not right" on any line: `POST /debriefs/{id}/feedback {kind: "not_right", target:
  <went_well id or finding key>}`. The line goes, and its records stop counting in later
  debriefs.

Tasks
- Task: `{key, finding_key, kind (resolve|retry|repair|recall|recall_item|lab|practise|reread|
  worked), main, title, reason, minutes, finish_condition, smaller_version, smaller_minutes,
  refs, workspace_id, goal_id, state (planned|card_only|not_now), action_id, action_state}`.
- `planned` tasks are ordinary suggested actions in that workspace's plan (`action_id`), so
  the existing plan card shows them with accept, shrink and drop. Add the task's `reason` as
  a "Why:" line. `card_only` tasks (no active goal in the workspace, no weekly minutes, or
  they no longer fit) show on the debrief card only.
- Refs on tasks open the right screen: `dsa_problem` (start a DSA session on it),
  `interview_question` (practice mode), `misconception` (its repair exercise), `recall_item`,
  `lab`.
- "Not now": `POST /debriefs/{id}/feedback {kind: "not_now", target: task.key}` drops the
  suggestion and greys the task.

Footer and controls
- Three quiet taps: Too much, Too soft, Too harsh -> `POST /debriefs/{id}/feedback {kind:
  too_much|too_soft|too_harsh}`. They lower the task count or move the tone one step; show a
  one-line "Got it: fewer tasks from tomorrow" style confirmation.
- Dismiss: `POST /debriefs/{id}/dismiss`.
- "Look over today so far" button on Today in the evening (after 17:00): `POST /debriefs/run`
  (202, returns the new debrief in `writing`; poll `GET /debriefs/{id}`). Findings only, no
  tasks. After two a day it answers 429 (`too_many_attempts`): show its message.
- Settings: `GET/PUT /debriefs/settings` `{enabled, write_after ("04:00"), tone
  (gentle|direct|blunt), max_tasks (1-3), telegram}`. PUT takes any subset.

History and the log
- `GET /debriefs?limit=30` -> `{items: [{id, local_date, covers_date, origin, state,
  went_well, noticed, tasks (counts), first_line}]}`: a dated list under the look-backs.
  `GET /debriefs/day/{local_date}` gives that day's full debriefs.
- `GET /evidence?days=21&topic=&polarity=mistake|strength` -> `{items: [Entry]}`, newest
  first. Entry: `{ref, at, day, workspace_id, source (interview|note_review|practice|exercise|
  recall|misconception|workshop|lab|dsa), topic, topic_key, polarity, categories, item, label,
  quote, note}`. Useful for a "What the debrief saw" page; not needed for the first version.

Telegram needs nothing: the morning message gains "Went well: …" and "Today's focus: …".

## 14. IDE link (added 2026-10-24)

The tutor and interviewer can read one practice folder in his editor. The VS Code/Cursor
extension (`ide-extension/`, ours) does the editor side, including its own side panel; the
web app needs the screens below. Backend in `src/assistant/ide/`; plan at
https://claude.ai/artifact/MtUotTfy4guoezg6BEKcyY. All routes are under `/api/v1`, signed in
as usual (the editor's bearer key is only for the extension).

Settings > Editors (new section)
- Pair: `POST /ide/devices {name}` -> `{id, name, code: "K7Q2-M9XP", expires_at}`. Show the
  code large, with "Type this into the editor: Assistant: Pair with the assistant" and a
  ten-minute countdown. The code is shown once; refresh the list to see the editor appear.
- List: `GET /ide/devices` -> `[{id, name, editor, created_at, paired_at, last_used_at}]`.
  Unpair: `DELETE /ide/devices/{id}` (its links pause at once).
- Nudges: `GET /ide/settings` / `PUT /ide/settings {nudges?, stuck_minutes? (2-30),
  hourly_cap? (1-6), excludes? [glob], keep_days? (0-365)}`. Copy: "Offer a nudge when I seem
  stuck" (switch), "after N minutes", "at most N an hour", "Never send these files" (extra
  patterns; .env, keys, build output and .gitignore entries are never sent anyway), "Delete
  copies of my files N days after a session ends".
- Install help: link to `ide-extension/README.md` steps (build the .vsix, Install from VSIX).

Linked folder chip (Workshop, DSA session, Interview, and study chat pages)
- `GET /ide/links/for/{kind}/{target_id}` (kind: workshop|dsa|interview|thread) ->
  `{link: null | Link}`.
- Link: `{id, label, mode (extension|watch), root_path, state (linked|paused|ended), target:
  {kind, id}, workspace_id, thread_id, view (shared|at_end), revealed, device: {name, editor}
  | null, files, active_path, problems: [{path, line, severity, message}], excludes,
  last_sync_at, created_at, ended_at}`.
- Chip text: "Linked to parking-lot · Cursor · read only" (paused: "paused"). Actions: Pause
  `POST /ide/links/{id}/pause`, Resume `/resume`, Unlink `/end`.
- No link: a quiet "Work in your editor" action explaining: VS Code/Cursor, run "Assistant:
  Link this folder"; other editors, "Watch a folder" (below).
- A workshop link has its own tutor chat (`thread_id`); offer "Open the editor chat".
- State for a richer view: `GET /ide/links/{id}/state` -> `{link, step: null | {id, workshop,
  ordinal, total, title, task, checks, files: [{path, purpose, exists}], hints_used,
  hints_total}, check: null | {at, scope, turn_id, state?, summary?, met?, of?}, notes:
  [{check, result (met|partly|not_met), message, path|null, line|null, end_line|null}],
  offer, nudge: null | {question, rung, wording, at}, running_turn_id, watching}`.
- Files viewer (optional): `GET /ide/links/{id}/files` and `GET /ide/links/{id}/file?path=`.

Watch a folder (Zed, IntelliJ, others)
- `POST /ide/watch {target_kind, target_id, label, root_path, view?, excludes?, request_id}`.
  `root_path` is the folder's full path on the Mac; a whole disk, home or the app's data
  folder is refused (422 with a message to show).
- Checks for a watched folder come from the web app: `POST /ide/links/{id}/checks {scope:
  "step"|"file"|"class", path?, symbol?, start_line?, end_line?, request_id}`. A "Check my
  step" button on the workshop page when its link is a watch link. Workshop checks return
  `{submission_id}`; the review lands like any workshop submission.

Workshop steps
- Steps can carry `files: [{path, purpose}]` (planned by the model or written by him:
  `POST /workspaces/{id}/workshops` step objects accept `files`). Show them under the task as
  a checklist; with a link, `state.step.files[].exists` ticks them.
- A submission from the editor has `kind: "file"`, `filename` = the path or "N files", and
  content as `=== path ===` blocks. Show each block as its own file with line numbers; the
  review quotes map to lines via `state.notes` while the link is live.

Interview setup (LLD and coding rounds)
- When an interview is linked, show "In your editor · shared as you go" (`view: shared`, the
  default for LLD) or "In your editor · seen when you're done" (`at_end`, the default for DSA).
  The choice is made when linking (`view` on `POST /ide/links`), so a setup toggle can pass it
  through the editor later; for now show it read-only.
- Long pastes in an interview are noted for the interviewer as facts (`ide_events` kind
  `paste`); nothing to show yet.

## 15. Project tasks (added 2026-10-24)

Hands-on tasks in two practice codebases written once and never changed by a task: Bazaar (a
Spring Boot shop, 11 modules) and CityPass (plain Java design rounds, 7 modules), 45 tasks.
A task copies the original into his practice folder (`ASSISTANT_PRACTICE_DIR`, default
`~/practice`) with one module's code taken out, as a workshop whose folder is watched, so the
existing workshop and IDE screens (section 14) do most of the work. Backend in
`src/assistant/practice/`; plan at https://claude.ai/artifact/DLLWMq6RrwBaJJNTcRLgzs. Routes
under `/api/v1/practice`, signed in as usual.

Practice page (new, under Learn)
- Projects: `GET /practice/projects` -> `{items: [{id, title, summary, stack, build, run,
  modules, tasks}]}`. One card each.
- A project: `GET /practice/projects/{id}` -> project plus `modules: [Module]`.
  Module: `{id ("bazaar.payments"), title, summary, scope: [path prefix], reads_from: [{path,
  why}], reading: [path], shows: [pattern], left_out: [idea]}`. Show the module list with
  `shows` as small tags.
- A module: `GET /practice/modules/{id}` -> Module plus `tasks: [Task]`. Task: `{id, kind
  (build|refactor|extend), title, brief, minutes, teaches: [..], steps: [{title, task,
  files}], project, module}`. This is also the "read it" view: list `reading` in order, each
  opening the original file read-only via `GET /practice/projects/{id}/file?path=` ->
  `{path, text}` (show with line numbers; Java highlighting if easy). `GET
  /practice/projects/{id}/files` lists every file. Show `left_out` as "Left out on purpose".
- Search: `GET /practice/tasks?about=&kind=&project=&limit=` -> `{items: [Task +
  done_recently]}`. A task he did in the last two weeks shows "done recently" and sorts last.

Starting and the open task
- Start: `POST /practice/sessions {workspace_id, task_id, request_id}` -> Session (201).
  Session: `{id, workspace_id, task_id, project_id, module_id, kind, title, folder, state
  (active|finished|ended), thread_id, link_id, workshop: {id, state, steps: [{ordinal,
  title, state}]}, scope, reading, stale, created_at, ended_at}`. 409 when one is already open
  (`details.session_id` names it; offer "Go to it"), or when the task needs a check after the
  code changed (rare; say "This task is being updated").
- After starting, show: the folder path with a copy button, "Open it in your editor", the
  scope ("You're working in payments/ only"), the first file to read, and "TASK.md in the
  folder has the steps". Then the usual workshop view for `workshop.id` (steps, hints,
  "Check my step", the reference once a step is done) and "Open the task chat" (`thread_id`).
  The link is a watched folder, so section 14's watch-mode "Check my step" applies as is.
- Open task banner (Learn home or Practice page): `GET /practice/sessions` -> `{items:
  [Session], active: Session | null}`. "Working on: Write the discount chain · step 2 of 3".
- End: `POST /practice/sessions/{id}/end` -> Session. Copy: "Stop this task? Your folder stays
  where it is." A finished workshop finishes the session by itself.
- History: the same list, newest first; finished and ended ones with dates.

Wishes (small, in a corner of the Practice page)
- `GET /practice/wishes` -> `{items: [{id, text, closest_task_id, state, created_at}]}`;
  `POST /practice/wishes {text, closest_task_id?}`; `PUT /practice/wishes/{id} {state:
  open|done|dropped}`. These are things he asked to practise that no task covers yet.

Chat
- The assistant offers tasks itself (tools `find_project_task`, `start_project_task`,
  `tour_module`, `save_practice_wish`, `draft_project_task`); show the usual tool activity line. A started task's
  result names the folder and scope; no extra UI needed.

Tasks the assistant writes (added 2026-10-24, later the same day)
- The assistant can write a new task for a module itself ("payments with an adapter per
  provider", "a naive version to refactor"), from a codebase map, in the same format as the
  45. Nothing is compiled; reviews judge the design by reading, and stubs are fine.
- Every Task and Session now has `written_by`: `catalogue` or `assistant`. Show a small
  "Written for you" tag on assistant ones; otherwise they look and start like any other.
- Drafts: `GET /practice/drafts` -> `{items: [Draft]}` (newest first, dropped ones left out).
  Draft: `{id, workspace_id, module_id, task_id, ask, state (preparing|ready|rejected|
  no_model|dropped), problem, original_is_answer, task: Task | null, created_at,
  updated_at}`. `POST /practice/drafts {workspace_id, module_id, ask, request_id}` -> Draft
  (201; 409 when three are being written). `GET /practice/drafts/{id}`; `POST
  /practice/drafts/{id}/drop` -> Draft.
- On a module's view: a "Write me a task for this" box (one line: what to practise) that
  posts a draft. While `preparing`, show "Writing it..." and poll the draft every few seconds
  (about a minute). `ready`: show the task card with Start (the usual `POST /practice/sessions`
  with `task.id`) and Drop. `rejected`: "That one didn't come out right" with `problem` behind
  a details toggle, and a Try again that posts a new draft with the same ask. `no_model`:
  "Needs a model; pick one in Settings".
- `original_is_answer: false` means the task asks for another design than the codebase has:
  under the task, say "There's no single right answer here: the original shows how it is now."
- The map: `GET /practice/projects/{id}/map?module=` -> `{project_id, module_id, text}`, the
  codebase map as Markdown (modules with what each uses and who uses it, the main flows, and
  where another design would fit; with `module`, that module's files and their roles). Show
  it on the project page as "How it fits together" (rendered Markdown, collapsible), and on a
  module's view with `module` set.

## 16. Notes made from sources (added 2026-10-28)

A teacher's note from one to eight sources: points read with exact quotes, then a note with the
assistant's own marks (highlights, sticky notes, margin remarks, sketches, worked examples,
checks, bookmarks), flashcards proposed as recall questions. The note is an ordinary study
guide in the library and renders in the existing reader (the sanitizer already keeps its
classes), so the reader needs no change. Backend in `src/assistant/notes/`; plan at
https://claude.ai/artifact/3njWYoMHKm4yuTk8xXYpkg. Routes under `/api/v1`, signed in as usual.

Make notes (Sources page: select sources, then "Make notes"; also on one source's row)
- Before asking: `POST /workspaces/{ws}/notes/estimate {source_ids}` -> `{characters, chunks,
  unread_chunks, already_read_chunks, calls, shape ("one call" | "outline and sections"),
  upper_bound_usd (null when not priced), models, live, minutes_to_read}`. Show "About N calls,
  at most $X" when `live`, else "No model is set up: the note will be the sources' own
  sentences, arranged by heading."
- Ask: `POST /workspaces/{ws}/notes/make {source_ids, focus?, length (short|standard|deep),
  figure_style (hand|clean), no_rush?, request_id}` -> 202 `{job}`. A small form: focus (one
  line, e.g. "for interviews"), length, sketch style. Follow the job as other jobs; when it
  succeeds `result` has `{note_id, href, title, sections, points, cited, left_out, known,
  recall_proposed, made_by}`. Toast: "Your notes on <title> are ready" -> open the note.
- Adding to a note it made: the same call with `target_note_id` and `input_revision` (the
  note's current revision); only notes the assistant made can be added to.

On a note made from sources (`GET /notes/{note_id}/build` -> `{report, spec, points, style,
note_revision, job_id, created_at}`; 404 means it wasn't made from sources: hide these)
- A "More" menu with: Print with answer key (`GET /notes/{id}/forms/print`, open in a new
  tab), Download PDF (`.../forms/pdf`; 422 `pdf_unavailable` means no Chrome: show its message),
  One-page sheet (`.../forms/sheet`, new tab), Anki deck (`.../forms/anki`, a download),
  Listen (`.../forms/listen` -> `{title, parts: [text]}`; play the parts one after another
  through the existing read-aloud (`POST /voice/speak`), or the browser's speech as fallback).
- Send to Web Notes: `POST /notes/{id}/web-notes {folder_id?}` -> `{page_id, path, created,
  folder_id, written_at}`. Toast: "Saved to Web Notes › From assistant. Review it there, then
  run npm run library to publish." A second send updates the same page (its old HTML stays in
  Web Notes history). 404 means no Web Notes folder is added under Sources: say so.
- Report panel (small, under the note): `report.left_out` ("What this note leaves out"),
  `report.known` ("Already in your notes"), `report.unread_chunks` (only when > 0).
- Mark as read: `POST /notes/{id}/read` when the note has been open for ~20 seconds.

Binder (Library: a "Binder" view for the workspace)
- `GET /workspaces/{ws}/notes/binder` -> `{notes: [{id, title, href, minutes, difficulty,
  summary, builds_on, sections, made_by, built_at, read_at, unread, new_since_read, recall:
  {proposed, active, reviews}}], links: [{from, to, why}], glossary: [{term, meaning, notes:
  [id]}], total_minutes}`. `notes` is already in suggested reading order. Show each with its
  time and difficulty, a "New" or "Not read" chip, and recall progress.
- `GET /workspaces/{ws}/notes/binder/page` is the same as a ready page (unit map sketch,
  reading order, shared glossary) for the reader iframe, if a page is quicker than a view.

Elsewhere, already wired
- Chat: the `make_notes` tool (source ids or up to five links, saved first).
- Extension 1.2.0: the popup has "Save and make notes"; capture returns `notes_job_id`.

## 17. Memory and finding things again (added 2026-10-29)

Memory now keeps itself current: what he states about his learning or work is saved at once
(undoable for a week, and only when his own message backs it), anything inferred, personal, sensitive or about other people waits for
his OK, a fact that changes replaces the old one (kept in history), and dated things get a
follow-up. Backend in `src/assistant/continuity/` (memory, recall, consolidation, followups,
tidy, when) and `src/assistant/retrieval/` (enrich, rerank, unified). Plan:
https://claude.ai/artifact/MLCCYyiuc476YnYBM6pGYY. Routes under `/api/v1`, signed in as usual.

Memory page (Settings › Memory, or its own page)
- `GET /memory?history=false` -> `{items: [{id, kind, text, workspace_id, personal, origin,
  basis (owner_statement|observed_attempts|assistant_hypothesis|legacy_unknown, from
  companion C1), review_after, last_confirmed_at, thread_id, message_id, event_on,
  valid_until, retired_at, replaced_by, pinned, returns, uses, last_used_at, lasting,
  undo_until, revision, ...}]}`. Retired ones (history) open in the C1 explanation view too
  (`GET /memory/{id}/explanation`, `can_edit` false for them).
  - Group by kind. Show `event_on` as a date chip and `valid_until` as "until 6 Nov".
  - `lasting` (he came back to it in 2+ sessions, or pinned): a small "lasting" mark.
  - Keep C1's basis wording. A saved-at-once statement has origin `auto` and links to his
    message (`message_id`): "from what you said on 29 Oct".
  - `undo_until` set and in the future: an "Undo" button -> `POST /memory/{id}/undo
    {request_id}`. It also brings back what an automatic update replaced.
  - Pin toggle -> `POST /memory/{id}/pin {pinned}`. Pinned ones always reach the assistant.
  - Edit (a correction: wrong wording) -> `PATCH /memory/{id} {text, expected_revision,
    event_on?, valid_until?, request_id}`. "It changed" (a new fact) -> `POST
    /memory/{id}/supersede {text, expected_revision, event_on?, valid_until?, request_id}`.
    Offer both in the edit sheet: "Fix the wording" and "This changed".
  - "No longer true" -> `POST /memory/{id}/retire {request_id}`; Forget stays `DELETE
    /memory/{id}?request_id=` (gone, also from summaries and search).
  - A "History" switch: `?history=true` adds retired ones, greyed, with "replaced by" links.
- Proposals (existing list, `GET /memory-proposals`) now carry `op` (add|update|retire),
  `update_record_id` (the memory an update or retire is about; C1's evidence updates use it
  too, with op add), `basis`, `event_on`, `valid_until`, `source` (memory_pass, chat, tidy_stale,
  tidy_merge, insight). Word them by op: add "Remember this?", update "Change this memory?"
  (show old -> new), retire "Clear this? It hasn't come up in two months" for tidy_stale,
  insight "A pattern I noticed" (with "Not quite" = dismiss). Accept takes an optional
  corrected `text`, as before.
- Switches -> `GET/PATCH /memory-switches {follow_ups, follow_ups_telegram, insights}`, next
  to the existing memory on/off and "personal in learning".

Chat
- A small "From memory" disclosure under an assistant reply ("Why did you say that?"):
  `GET /messages/{message_id}/memory` -> `{items: [{kind (memory|follow_up), id, used, text,
  memory_kind, retired}]}`. Show used ones first; each memory links to its Memory page row.
  Hide the disclosure when the list is empty.
- Tool activity lines already render for the new tools: Remembering..., Updated a memory,
  Forgot a memory, Checked what it remembers, Looked at recent sessions.
- When `propose_memory` saved at once the reply says so; a toast "Saved to memory · Undo"
  (Undo -> the undo route with the new id from the tool result, if you show tool results)
  is nice but optional.

Follow-ups (Today, Me space)
- `GET /follow-ups` -> `{items: [{id, text, due_on, state (open|asked), outcome, personal,
  workspace_id}]}`; `?all=true` adds done and dismissed. A small list on Today in Me:
  "Coming up: Acme interview, 5 Nov". Each has Done (with an optional outcome line) and
  Dismiss -> `POST /follow-ups/{id} {state: done|dismissed, outcome?}`.

History (Library, or a "Sessions" tab in a workspace)
- `GET /episodes?workspace_id=&level=session|week|month&personal=` -> `{items: [{id, level,
  title, summary, starts_on, ends_on, origin, workspace_id}]}`, newest first. A timeline:
  months, then weeks, then sessions. `personal=true` only in Me.

Search
- One box over everything: `GET /workspaces/{ws}/search/all?q=&personal=` -> `{material:
  [search hits], memories: [{id, kind, text, as_of}], sessions: [{title, summary, from, to,
  workspace}], messages: [{thread, workspace, who, when, text}], dates: {from, to} | null}`.
  Show four groups; when `dates` is set, show "Searching 27 Oct" as a removable chip. Time
  phrases work in the box ("kafka last week").
- Library "Missing topics": `GET /workspaces/{ws}/missing-topics` -> `{items: [{query, times,
  last_at, found_nothing}]}`: questions his material didn't answer well. Each row has
  "Find sources" (opens the existing research or capture flow with the query filled in).
- Search hits from `/workspaces/{ws}/search` are unchanged; a hit with `score < 2` is a loose
  match: show it lighter, with "loose match".
