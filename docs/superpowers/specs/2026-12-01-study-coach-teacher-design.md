# Study Coach as a Teacher: Model-Led Understanding, Decisions and Letters

Revision 2, 1 December 2026. **Approved by the owner on 1 December 2026** after the design
discussion and builder check (§6.8).
This **supersedes** the parts of
[the 26 November study-coach design](2026-11-26-study-coach-design.md) named in §10; everything
else in that document (privacy, Gmail consent and verification, outbox idempotency, sleep/wake,
encryption boundary) still governs. Review that triggered it:
`notes/2026-12-01-study-coach-mail-review.md`.

### Follow-up after the December 2 delivery incident

Send Now uses a separate workflow. It gathers dated learner instructions, assignment
activity, replies, and earlier correspondence. A model reads what the owner wants, the
teacher prepares the work, and a separate model reviews the draft before it can reach the
outbox. The review can request one revision. An explicit request for work needs an
assignment in the message itself, with concrete choices from the supplied practice list.
A correction to earlier work can replace that assignment once delivery is confirmed.

Scheduled correspondence still uses the occasion-specific teacher instructions. An
automatic check-in can stay quiet when it has nothing useful to add. If generation fails
validation, no raw output or template is sent. Each scheduled slot uses one channel.
The existing rules for deciding what to teach, interpreting real missed sessions, and
preserving the owner's preferences still govern. This update supersedes the earlier
one-call design for requests and the template fallback in §6.5.

## 1. Intent

The Study Coach should act like a personal teacher who has agreed a goal with a student, not like
a form that reacts to keywords. It reads what the owner says, works out what it means, makes its
own teaching decisions toward the agreed goal, and writes to the owner the way a thoughtful
teacher writes a note by hand.

Today the coach is rigid in three places, and each one makes it worse at its job:

- **Replies are matched against fixed phrases** (`study_coach/directions.py`). "Done!" counts,
  "Done, it was fun" does not; "I want to study a bit less this week" renames the track to
  "a bit less this week", stales every step and unlinks subscriptions.
- **The setup chat is model-led but fronted by patterns** (`instructions()`,
  `starts_subscription`, `_REMINDER_SETUP`, the `for <title>,` prefix) that act before the model
  sees the message.
- **Morning and evening letters are templates** (`delivery.py` `_email_body`, `_letter_context`,
  `_teaching_note` keyed on the first word of the finish condition). Only the choice of step uses
  a model, and step size follows fixed rules (halve after "too much", etc.).

## 2. Goals

1. **Understand every reply with a model.** Email replies (and app check-in notes) are read by a
   cheap model into a fixed structure. No phrase lists decide meaning.
2. **Teacher judgement over tomorrow's work.** The coach decides, with reasons it can act on:
   - *Not done for lack of time* → the same assignment again next session.
   - *The same assignment missed three or four sessions running* → stop assigning and ask what
     is getting in the way; invite a conversation about what to change.
   - *Didn't understand / got stuck / only partly done because it was hard* → reframe: break it
     down, change the angle, step back to a prerequisite, or make it easier. The unfinished part
     is remembered and comes back later.
   - *Asks for smaller when the work is already small, with no reason, or repeatedly* → the coach
     does not simply comply. It may keep the assignment, try a different approach, or ask.
   - The student and teacher agree on the goal; the teacher owns how to reach it.
3. **Letters that read as personally written.** Natural above all: the model chooses what to say
   and how, letter by letter, with no fixed format. See §6.4.
4. **Topics the coach can propose.** When the owner hasn't said what to cover, the coach proposes
   a starting outline in the setup chat ("For HLD I'd start with load balancing, caching,
   sharding, queues… add or drop anything"). If a track was created by form with no topics, the
   first morning letter carries that proposal alongside the first assignment. Owner-supplied
   material is optional; the coach may suggest material itself.
5. **The setup chat decides when it knows enough.** It offers the existing start control when it
   judges it has enough to begin. The owner can keep talking instead. Starting works either by a
   clear approval in a message ("looks good, give it a go") or by the existing button/form.

## 3. Non-goals

- No visible score, percentage, progress bar or "x of y topics covered".
- No fixed curriculum or calendar shown by default (unchanged from the 26 Nov spec). The outline
  is shown when asked or when proposing it.
- No new delivery channels, no change to Gmail consent/verification/outbox/sleep-wake behaviour.
- No general inbox reading; reply intake stays limited to verified, thread-matched self-replies.

## 4. Anti-goals (failure even if it "works")

- Letters that feel templated or robotic in any way: a recognisable skeleton, the same set of
  points every day, form-like fields, stock openings.
- Meta-justification: "You said X in your last reply, so I've done Y." Feedback shapes the letter;
  it is not quoted back as a reason.
- Textbook tone: explanations that read like a reference book rather than a note from a person.
- A coach the student can talk into trivial work. Shrinking until the exercise is worthless is a
  failure.
- Medical or health diagnosis.
- Piling up work: a carried-over assignment **replaces** the next one; two assignments never stack.
- Silent goal changes from ambiguous wording.

## 5. Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| **A** | **One teacher call per letter.** A conversation-tier call gets the full picture and returns the decision, the assignment and the letter together. A cheap call reads each reply. | ~2 main-model calls/day + 1 cheap call per reply. Decision and prose come from the same reasoning, so letters stay coherent. If a call fails, that note falls back to a template. | **Chosen by the owner.** |
| B | Read → decide → write as three separate calls. | ~4 calls/day, more code; easier to test each step, but the writer only sees a summary of the decision, which is where "you said X so I did Y" prose comes from. | Rejected. |
| C | Deterministic teacher rules in code; model only reads and writes. | Cheapest and predictable, but it is the rigidity this revision removes; the coach can't make its own calls. | Rejected. |

## 6. Decided design

### 6.1 Reply reading (`study_reply_read`, light tier)

Input: the quote-stripped reply text (existing `replies._new_text` bounds stay), the note it
answers (occasion, assignment title/finish/minutes), the direction's title/goal/topics, today's
local date. Captured course text is never included.

Output (fixed JSON schema):

```
outcome:      done | partial | not_done | unclear | none
reason:       time | too_much | difficulty | understanding | motivation | circumstance | other | none
reason_text:  short paraphrase, <= 200 chars, may be empty
requests:     [{kind: pause | resume | goal | deadline | pace | tone | availability
                     | time_cap | workload | topics | other,
                detail: <= 300 chars,      # paraphrase for the teacher; never written to settings
                value: typed per kind (see §6.8.1) or null,
                explicit: bool}]          # explicit = a clear instruction, not musing
wants_conversation: bool                  # the owner is asking to talk something through
summary:      one neutral line for the coach's notebook, <= 200 chars
```

What the code does with it (deterministic):

| Output | Applied by code |
|---|---|
| `outcome` | Recorded as a self-report on the assignment (never as evidence or mastery). |
| `pause`/`resume`, explicit | Applied immediately (unchanged rule). |
| `goal`/`deadline`/`pace`/`tone`/`availability`, explicit | Applied as today: the explicit instruction is the decision. Goal changes stale dependent candidates as today but **keep subscription links**. |
| same kinds, not explicit | Not applied. Passed to the teacher, whose next letter asks. |
| `workload`, `topics`, `other` | Never applied by code. Passed to the teacher as input; the teacher decides. |
| `wants_conversation` | The reply text is added to the app discussion and the teacher's next letter invites it. |

Every reply is still stored in the app discussion as today. If the reader is unavailable (no live
model, budget refused, invalid output twice), the reply is kept as **pending** in the vault and
included raw in the next teacher call, which then reads it itself. Nothing is guessed from
keywords. Telegram `/study <state>` commands stay: they are explicit choices, not guesses.

### 6.2 The teacher call (`study_teacher`, conversation tier)

Runs for each scheduled morning and evening note, and for on-demand "fresh note" requests (which
replace `study_requested_email`).

Input (as data, never instructions): direction (title, goal, pace, tone, target date,
preferences, availability); session minutes available today (computed by code as today:
availability, already-planned time, pace caps); the topic outline; the assignment log for this
track (last ~10 with outcomes, set-aside items); reply readings and pending raw replies since the
last note; the coach's notebook; the last three letters' text; allowed resources (subscription
links, captured-source titles/links, practice candidates with ids, as today); occasion
(morning / evening / requested / first letter).

Output (fixed JSON schema):

```
move:        new | continue | carry_over | reframe | step_back | check_in
assignment:  {title, what (2–4 sentences), finish_condition, minutes, topic,
              resource_ids: [...], problem_ids: [...], set_aside_ids: [...]} | null
outline:     {add: [topic], drop: [topic], mark: [{topic, status: planned|working|covered|set_aside}]}
notebook:    the coach's private notes, replacing the previous, <= 800 chars
letter:      {subject, body}
```

- `check_in` means "stop assigning and ask"; `assignment` is then null. Evening notes normally
  carry no new assignment (`move: continue`, `assignment: null`) and ask how today went.
- `carry_over` re-issues the same assignment (same id); `reframe`/`step_back` create a new one
  linked to its parent and may put the unfinished one in `set_aside_ids` to return later.

Code validates before anything is saved or sent: `minutes` ≤ session minutes; `resource_ids` and
`problem_ids` come from the supplied sets (links are inserted by code, never written by the model);
`assignment` present unless `move` is `check_in` or the occasion is evening; outline size ≤ 30
topics; letter length bounds; the letter contains no URL that is not one of the allowed
resources. A validation failure is retried once, then the template fallback is used (§6.5).

### 6.3 Assignment log and topic outline (replaces step heuristics)

Stored inside the existing encrypted study vault, per track:

- **Assignment**: id, topic, title, what, finish_condition, minutes, move, parent_id, state
  (`assigned`, `done`, `partial`, `not_done`, `set_aside`, `returned`), self-reports with dates,
  created date. Replaces the role of generated `milestones` for daily work. Milestones extracted
  from captured sources remain as candidate material in the teacher's input.
- **Outline**: ordered topics with status (`planned`, `working`, `covered`, `set_aside`). Private;
  shown in the app on request and quoted in a letter only when proposing or revising it.
- **Notebook**: the coach's own short notes on how the owner learns ("worked examples land
  better than reading"). Gives continuity without quoting replies.

The "same assignment missed three or four sessions" rule is the teacher's judgement from the log,
not a hard-coded counter.

### 6.4 Letters

**The rule is naturalness.** The letter should read like a note a personal teacher wrote by hand
to one student. The model decides what goes in, in what order, at what length and in what voice,
whatever makes this particular letter read better, clearer or more personal today. There is no
checklist of sections or points to cover, and two letters should not feel built from the same
skeleton (the last three letters are supplied so it can tell).

Things it *may* draw on when they help, never because they are required: why this piece follows
what came before, how progress seems, how the owner's feedback shaped the choice, a thought about
the topic itself, encouragement grounded in what actually happened, a suggestion for a break,
a question. Any of these can appear anywhere, briefly or at length, or not at all.

The only firm limits (tested by owner review, §8):

- When there is an assignment, the owner can tell from the letter what to do and roughly how
  long it takes, in whatever wording reads naturally. Resource links are appended by code.
- Nothing invented: no progress, history, quotes or preferences that aren't in the input.
- Feedback can be referred to, but it isn't presented as the justification ("you said X, so I
  did Y" as the reason is out).

**Tone is the model's judgement.** The owner is an adult using this for their own study. Praise,
lecturing, firmness, teasing about a broken streak or a nudge of guilt are all allowed when the
model judges they will work; none is required. The prompts and any output checks for these
policies must not ban them. If the coach is ever offered to someone else (for example a minor),
add an owner-visible "gentle tone" toggle then; it is out of scope now.

### 6.5 Fallbacks and cost

- Model unavailable, budget refused, or output invalid twice: the note uses the existing template
  (`_email_body` / `_message`), labelled `wording: template` internally. Replies stay pending (§6.1).
- Budget admission and attribution use the existing `run_policy` path. Expected volume per owner:
  2 teacher calls/day + 1 light call per reply + chat turns + on-demand notes.
- Timing: the morning teacher call is queued as a job at the morning time (same idempotency key
  shape as today's `study.direction.next`). The tick sends the prepared letter when it is ready
  and the track revision still matches; if it isn't ready within 10 minutes, the template note is
  sent instead. The one-current-note wake rule is unchanged.

### 6.6 Setup chat

- Remove the pattern front-runners: `instructions()` before the model, `starts_subscription`,
  `_REMINDER_SETUP`, the `for <title>,` prefix selection and the legacy "add this subscription"
  recovery. The model decides what the message means.
- Extend `study_coach_chat` output with `changes: [{kind, detail, explicit}]` (same kinds as §6.1)
  and a new decision `start` for a clear approval of a shown direction draft; the code then calls
  the existing `start_coaching` with that draft's id. Explicit settings changes on an existing
  track apply as in §6.1; a goal change on an active track stays a draft for review (as today).
- The model offers a direction draft (which shows the existing start control) when it judges it
  has enough. It may continue the discussion instead; there is no required question sequence.
- When the owner gives no topics, the chat proposes an outline as part of the draft; the outline
  is saved with the track on start.
- Keep `model_subscription_details` (it stops the model inventing a provider or link the owner
  never gave); it validates rather than guesses.

### 6.7 Engagement backstop

Keep the deterministic outer limits from the 26 Nov spec: ten scheduled study days with no reply
or recorded activity → one reset letter, then at most four weekly notes, then pause. Remove the
"three too_much/blocked reports in a row → replan" trigger; the teacher's `check_in` move covers
that case with judgement. Reset and weekly letters may be written by the teacher call with
`occasion: reset | weekly` and `assignment: null`, falling back to today's text.

### 6.8 Settled details (builder check, 1 Dec)

Calls made by Claude after the builder check; the owner can overturn any of them.

1. **Typed values.** Each request kind carries a typed `value`: `pace` and `tone` from their
   enums, `deadline` an ISO date, `availability` either `{weekly_minutes}` for the track or
   `{weekday: minutes}` for the shared schedule, `time_cap` `{date, minutes}`, `goal`
   `{goal ≤ 550, title ≤ 160}` written by the model as a proper title, never the raw reply.
   Code writes only `value`, and only when `explicit` and well-typed; `detail` is never written
   to settings. The same shape is used for chat `changes` (§6.6).
2. **A time cap is a fact, not a preference.** "Only 20 minutes tomorrow" is enforced by code as
   that day's session-minutes ceiling (as `next_session.max_minutes` is today). "Make it smaller"
   with no time reason is `workload` and goes to the teacher.
3. **Pending replies.** A reply the reader couldn't process is retried on every poll once a model
   is available; after 7 days it is moved to the app discussion as unread and stops being pending.
   While any reply on a track is pending, scheduled notes for that track are **held, not sent as
   templates**, because the reply may be a pause. No keyword path is added.
4. **Template content.** The fallback re-issues the open assignment from the log (a carry-over);
   with no open assignment it sends a short note with no assignment. `selection.py` keeps only
   the session-minutes calculation; its step choice, halving rules and the DSA
   `generation_key` flow are removed. A fallback writes nothing new to the log except the
   re-issue.
5. **Late or stale teacher output is discarded whole** (assignment, outline, notebook and letter)
   if the template was already sent for that slot or the track revision changed. The next call
   starts from the saved state.
6. **Requested notes.** Occasion `requested` may include an optional extra piece logged as
   `extra`; it never replaces the day's assignment. With no track (setup discussion) there is no
   assignment. A missing model returns an error as today; no template on request. Replies to
   requested notes are read like any other reply.
7. **Telegram** receives the same teacher letter as email (one call per slot). The `/study …`
   answer list moves to the bot's help text instead of being appended to letters.
8. **After `check_in`.** The track moves to `replan_needed` and the check-in letter counts as the
   reset letter; daily notes stop, and the existing weekly backstop (≤4, then pause) applies.
   Any reply resumes the conversation; the teacher decides when assignments restart.
9. **Track targeting in chat.** The `for <title>,` prefix goes; the app always sends `track_id`
   for a selected track, and with no selection the chat is the setup discussion.
10. **How the owner reports (owner decision).** Reporting should feel like talking, not filling
    a form.
    - *Email:* no buttons or answer lists; a plain reply, read by `study_reply_read`.
    - *App:* the check-in form and its outcome/adjustment buttons are removed. The owner tells the
      coach in the Study Coach chat for the selected track. `study_coach_chat` output gains a
      `report: {outcome, reason, reason_text} | null` (same enums as §6.1) when a message reports
      on the current assignment, plus the `changes` list; no separate reader call.
    - *Telegram:* keeps fixed quick commands for speed: `/study done | partial | not_today |
      stuck | pause | resume`, mapped to outcome/reason (`stuck` → `not_done` + `difficulty`;
      `too_much` is accepted as an alias → `not_done` + `too_much`). Free text after the command
      is read like an email reply.
    - No channel has a direct shrink/defer/replace/drop control; those are said in words and
      weighed by the teacher. Pause and resume stay direct everywhere.

## 7. What is removed or replaced

| Today | After |
|---|---|
| `directions.py` (`instructions`, `checkin_state`, `interpret_reply`, session/blocker regexes) | `study_reply_read` (§6.1); module deleted except anything still used by Telegram commands |
| `selection.py` step choice, halving and lightening rules | Teacher call (§6.2); keep the session-minutes calculation as a guardrail |
| `study_direction_next` policy and job | `study_teacher` job |
| `study_requested_email` policy | `study_teacher` with `occasion: requested` |
| Template letters | Fallback only |
| `engagement.should_replan` overload branch | Removed; silence branch kept |

## 8. Verification

- Deterministic tests with fake model outputs: schema validation, every row of the §6.1 table,
  carry-over replaces rather than stacks, set-aside items return to the teacher's input,
  invalid outputs fall back, pending replies are read by the next teacher call, goal changes
  keep subscription links.
- Case matrix: extend `notes/matrices/study-coach-mail.md` with the teacher moves and reply kinds.
- Reply-reading eval: `evals/study_correspondence/` cases covering the review's sample replies
  ("Done, it was fun", "completed thanks", "Not today, busy with work", "pause for a week",
  "I want to study a bit less this week", "make it smaller" on a small task), run against the
  live light model only with owner approval and a budget cap.
- Letter quality: owner reviews a sample of ~10 generated letters across moves for naturalness,
  variety and the anti-goals in §4.

## 9. Left to the builder

- Exact prompt wording, as long as §6.4 and §4 hold.
- How many past letters/assignments fit in context (defaults above are starting points).
- Migration of existing `milestones`/`checkins` into the assignment log (keep history readable;
  no data loss).
- UI: where the outline is shown on request and how pending replies appear in delivery status.

## 10. Changes to the 26 November spec

- §5 "When work is missed or felt excessive … offer shrink, defer, replace, pause, or drop" and
  §6 "If the owner reports overload, the next plan should offer a practical reduction" are
  replaced by §2.2 here: the coach decides between carry-over, reframe, step back, holding firm,
  or asking.
- §5 "Do not carry unchosen work as debt" is narrowed: re-issuing the same single assignment is
  allowed; stacking work is not.
- §6 Reply decisions: "A temporary request such as 'less tomorrow' changes the next workload only"
  becomes "is input to the teacher's decision".
- §6 "Personalization and generation constraints": the template remains the fallback, not the
  default.
- §3 Excluded "Streaks, guilt, escalating reminders", §5 "Do not display or protect a streak",
  and §6 "avoid repeated generic praise and avoid describing a user as lazy, weak, behind" no
  longer bind letter tone; see §6.4. The no-diagnosis and nothing-invented rules stay.
