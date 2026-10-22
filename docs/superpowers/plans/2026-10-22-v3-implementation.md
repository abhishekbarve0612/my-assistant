# V3 plan: adaptive learning, workshops and better thinking

This is a draft for Abhishek's review. Nothing in it is built until he approves it. It turns
the V3 section of `docs/roadmap.md` (the learning work that was V2 before the review) into
tasks, in the same shape as the V2 plan. V1's rules still apply: tests first, owner
scoping, request IDs on mutations, a commit per task, demo mode first, and migrations in
the 700s.

## Where V3 starts from

V1 and V2 already record most of what V3 needs, so V3 is mostly about using that evidence
better rather than collecting new kinds of data.

- **Attempts and feedback.** Every practice answer, interview answer and note review leaves
  an attempt with quoted marks or scores. V3 looks across them for repeated mistakes.
- **Recall items.** They come back at fixed steps today (1, 3, 7, 21 and 60 days). V3 makes
  the next date depend on how the answer went.
- **Interview readiness.** Weak dimensions already turn into suggestions. V3 links them to
  the same mistake records as ordinary study.
- **Bookmarks, goals and the weekly check-in.** V3 adds a session intention, parked
  tangents, and a monthly look back built on real evidence.

## What V3 leaves out

- **Running code.** The Workshop Partner reviews what he submits; it does not execute it.
  A sandbox needs its own design and limits, so it waits.
- **Interactive pages and scenario laboratories.** These need an isolated renderer. They
  move to a later version unless he wants them sooner.
- **OCR, embeddings and reranking.** These are added only if the retrieval check in task
  G1 shows that word search misses things in his own notes.
- **Mastery percentages.** Nothing shows a made-up "you know 73% of graphs". The app shows
  evidence: what was answered, when, with how much help.

## Decisions to confirm

| # | Decision | Recommendation |
| --- | --- | --- |
| 1 | Order of work | Phase C first (learning from repeated mistakes and smarter recall), because V1 and V2 already produce the evidence it needs. Then D (better sessions and the Thinking Partner), E (Workshop Partner), and F (preparation and look-backs). |
| 2 | How a mistake becomes a "misconception" | The assistant proposes one only after the same pattern shows up in at least two attempts, reviews or interview scores. He confirms, rewords or dismisses it. Nothing is stored silently. |
| 3 | When a misconception counts as fixed | After two later correct answers on different days without hints. He can also close it himself. |
| 4 | How recall dates adapt | The next gap depends on the result (right, partly right, wrong), hints used and his own confidence rating. Each item shows one line on why it is due today. He can pin, slow down or retire any item. |
| 5 | Workshop Partner scope | Small projects split into steps with acceptance checks and three hint levels. He submits pasted code, a file or a diff. No code is run in V3. |
| 6 | Thinking Partner and decision journal scope | Learning, career and project choices only. Personal life decisions stay out unless he chooses to widen it later. |
| 7 | Background preparation budget | At most 2 preparation jobs a day, on the cheaper tier, counted inside the daily spending cap, and only for an active goal. Jobs stop if the goal or its inputs change. |
| 8 | Mentor character voice | Include it as a small optional task at the end (a short list of voices on top of the directness setting), or drop it from V3. Recommend including it, last. |

## Phase C: learn from repeated mistakes

### C1. Misconception records

- **Migration 700.** `misconceptions` (owner, workspace, statement in his words, topic,
  state: proposed, open, repairing, resolved or dismissed, timestamps) and
  `misconception_evidence` (links to attempts, note-review marks and interview scores, each
  with its quote).
- **Proposal job.** After feedback is published, a background job looks for the same
  pattern in his recent evidence. When it finds two or more, it proposes a misconception
  with the quotes that support it. The proposal is checked: every link must exist and every
  quote must appear in its source.
- **Owner control.** He can accept, reword, merge two, or dismiss. Dismissed patterns are
  not proposed again for the same evidence.
- **Done when:** a single mistake never produces a proposal; two do; a proposal with an
  invented quote is rejected; deleting an attempt removes its link and a misconception left
  with no evidence goes back to proposed.

### C2. Targeted repair and teach-back

- **Repair exercise.** For an open misconception, the assistant writes one exercise aimed at
  it, with an expected answer or rubric that is checked before it is shown.
- **Teach-back.** He explains the idea in his own words, as a short note or in chat. The
  review reuses V1's note-review marks (red, amber, blue, green) with quotes.
- **Resolution.** Two later correct answers on different days without hints move it to
  resolved, as in decision 3. A wrong answer moves it back to open.
- **Done when:** resolution needs two separate days; hinted answers don't count; the
  teach-back review quotes his text.

### C3. Adaptive recall

- **Scheduling.** Replace the fixed steps with a rule he can read: a correct answer grows the
  gap, a partly correct one keeps it, a wrong one or a hinted one shortens it, and low
  confidence shortens it a little. Gaps stay between 1 and 120 days. Existing items keep
  their current date.
- **Explanation.** Each due item shows "why today", for example "Last answered partly right
  9 days ago".
- **Controls.** Pin (keep the date), slow down, retire. The daily review slot cap from V1
  still applies, and overdue items spread across days instead of piling up.
- **Done when:** the same history always gives the same date; the "why today" line matches
  the stored history; a backlog of 40 overdue items never puts more than the cap on one day.

### C4. Varied application exercises

- **Formats.** For a recall item or misconception, rotate between explain it, apply it to a
  new case, spot the mistake, and compare two approaches. The same format isn't used twice
  in a row for one item.
- **Checks.** Each generated exercise carries an expected answer or rubric and the source it
  draws on. If any part fails its check, the whole exercise is rejected and nothing is
  shown.
- **Done when:** an exercise without a checked answer never reaches him; formats rotate; the
  source link opens the right place.

## Phase D: better sessions and thinking

### D1. Session intention and tangent parking

- When a thread starts, he can write one line on what the session is for. The bookmark at
  the end says whether it was met.
- When the conversation drifts, the assistant offers to park the tangent: a short note with
  a link back to the message. Parked tangents show in the workspace and can become a to-do
  or a new thread.
- **Done when:** parking never happens without his tap; a parked tangent links to the right
  message; the intention shows in the bookmark.

### D2. Assistance depth and explanation preferences

- Explicit feedback such as "shorter", "more examples", "show code first" or "explain with a
  diagram" is proposed as a preference for the workspace. He confirms it before it sticks.
- The context packer includes confirmed preferences. He can see and remove them in Settings.
- **Done when:** a preference is never inferred silently; removing it changes the next turn.

### D3. Thinking Partner and decision journal

- **Role.** A fifth role, Thinking Partner, for questions like "should I learn Kafka or go
  deeper on Spring first?". It works through assumptions, options, a small experiment and a
  decision. Different viewpoints are labelled as the model's, not as independent checks.
- **Journal.** Migration 701, `decisions`: question, assumptions, options, chosen option,
  experiment, review date and outcome. The review date becomes a reminder. Scope as in
  decision 6.
- **Done when:** a decision can only be saved with at least one assumption written down; the
  review reminder fires; reviewing it records what happened next to what was expected.

### D4. Repair an earlier answer

- From any past attempt he can choose to improve it. The assistant helps him rewrite it
  before offering its own version. The original stays, and the new one is a linked revision
  that counts as new evidence.
- **Done when:** the original is never overwritten; the assistant's version appears only
  after he tries or asks.

## Phase E: Workshop Partner

### E1. Workshop projects

- **Migration 702.** `workshops` and `workshop_steps`: a small project (for example "a rate
  limiter in Spring Boot") split into steps, each with acceptance checks written as a
  checklist, three hint levels (nudge, pointer, worked step) and a reference note kept
  hidden until he finishes or asks.
- **Generation.** Steps and checks come from a model call that is checked: each check must be
  testable by reading the submission. Rejected outputs are not shown.
- **Submission and review.** He pastes code, uploads a file or a diff. The review quotes the
  submission against each check and records hints used, as interview feedback does.
- **Done when:** a review without quotes is rejected; hint use shows in the feedback; nothing
  runs his code.

### E2. Workshop screens

- A Workshops area in the workspace: project list, current step, submission box, review, and
  the next step. Works at 768 to 1440 pixels and with the keyboard, like the Interview area.

## Phase F: preparation and looking back

### F1. Bounded background preparation

- For an active goal with work coming up, a background job prepares one useful thing: the
  next exercise, a better reference from his library, or a study-guide section. Limits as in
  decision 7.
- Results arrive as quiet cards in the inbox. A job whose goal or inputs changed is cancelled
  before it spends anything.
- **Done when:** the daily limit holds; a changed goal cancels its job; nothing is prepared
  for a paused goal.

### F2. Evidence-based look-backs

- Extends the weekly check-in with a monthly look-back (frequency set by him): resolved
  misconceptions, recall results, interview score changes with their evidence labels, and
  plans that changed. Every number links to the records behind it.
- **Done when:** every figure matches its records; there is no wording that predicts a result.

### F3. Session preparation on return

- Opening a workspace after a break shows where he left off, parked tangents, what is due,
  and anything prepared in F1, in a few lines.

### F4. Mentor character voice (optional)

- A short list of voices layered on the directness setting. Evidence rules and the care
  guardrails don't change with the voice.

## G. Evidence and release

- **G1. Retrieval check.** A small set of questions answered from his own notes, measuring
  whether the right note comes back. Embeddings or OCR are proposed only if this shows a real
  gap. The same check would decide on semantic duplicate matching for interview questions.
- **G2. Evals.** New cases for misconception proposals (no invented quotes, no proposal from
  one mistake), exercise checks, Thinking Partner behaviour, and workshop reviews.
- **G3. Release notes.** `docs/release/v3-evidence.md` in the same form as V2.

## Still open from V2

These don't block V3 planning, but they still need him: a small budget for one live
calibration run (about 20 calls), one or two of his question files, the phone test on
Android and iPhone, where the repository should live, and Google Calendar sign-in.
