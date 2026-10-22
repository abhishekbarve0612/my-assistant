# V3 release evidence

Recorded 22 October 2026, on commit `bdf429b` and the commit that adds this file. The
environment was Linux 6.18 (a cloud build container), Python 3.13, Node 22.22 and headless
Chromium. Everything ran in **demo mode**: no live model has been called, and nothing has
been deployed or pushed anywhere.

V3 is the learning work that was planned as V2 before the phone and interview work moved
ahead: learning from repeated mistakes (Phase C), better sessions and thinking (Phase D),
the Workshop Partner (Phase E), and preparation and looking back (Phase F). It follows the
plan in `docs/superpowers/plans/2026-10-22-v3-implementation.md` and its eight confirmed
decisions.

## Automated checks

| Command | Result |
| --- | --- |
| `uv run pytest -q` | 647 passed (about 105 s) |
| `uv run ruff check .` and `ruff format --check .` | clean |
| `uv run python -m evals.v1.run --demo` | 65/65 cases passed (24 V1, 22 V2, 15 V3, 4 calibration groups) |
| `uv run python -m evals.v3.retrieval` | right section first for 15 of 16 questions; in the top 3 for all 16 |
| `npm --prefix web run typecheck` | no errors |
| `npm --prefix web test -- --run` | 111 tests in 23 files passed |
| `npm --prefix web run build` | built; JS 372 kB (104 kB gzip), CSS 43 kB |

## Browser acceptance (demo mode)

The app was started with `python -m assistant run` against an empty data folder. Through the
API: onboarding completed, one workspace, a Thinking partner thread with an aim and a parked
side question, one decision with a review date, and a workshop with two steps he wrote.
Headless Chromium then opened it at 768 and 1440 pixels wide.

- The conversation showed the session aim with Done / Partly / Not done, and the Parked and
  "How I explain things" lists.
- In Workshops, using only the keyboard, it typed a submission, sent it, saw "No model is
  connected to review it", ticked both checks and saved them. Step 2 opened.
- Decisions showed the saved decision with its review date. Me made a look-back on request.
- No page scrolled horizontally at either width, and there were no script errors.

Screens: [Conversation at 1440](screens/v3_1440_conversation.png),
[Workshop at 768](screens/v3_768_workshops.png),
[Decisions at 1440](screens/v3_1440_decisions.png),
[Look back at 768](screens/v3_768_lookback.png).

## Checklist

Each line names the tests that cover it (in `tests/` unless marked web or eval).

| Done-when item | Evidence |
| --- | --- |
| C1: a misconception is proposed only from two or more quoted answers and opens only when he confirms; merge, reword, dismiss | `test_misconceptions` (6); evals `misconception-*` (3); web `Misconceptions.test.tsx` |
| C2/C4: exercises rotate formats, never give the answer away, cite only given material; teach-back needs no model | `test_exercises` (8); evals `exercise-*` (4) |
| C2: fixed after two clean, unhinted answers on different days; a wrong answer reopens it | `test_two_clean_days_resolve_it_and_a_wrong_answer_starts_again` |
| C3: gaps of 1 to 120 days by a readable rule, a "why today" line, pin / less often / retire | `test_adaptive_recall` (13); web "Adaptive recall" in `Misconceptions.test.tsx` |
| D1: an intention steers the turn until he marks it; the assistant only offers to park; parked items become a to-do or a thread | `test_focus` (first four); web `Focus.test.tsx` |
| D2: a preference is never inferred silently; removing it changes the next turn | `test_a_preference_applies_only_once_confirmed_and_removing_it_changes_the_next_turn`; web `Focus.test.tsx` |
| D3: Thinking partner leaves the choice to him and keeps personal life out; decisions need assumptions, and a review date becomes a to-do | `test_decisions` (4); evals `thinking-partner-*` (2); web `Decisions.test.tsx` |
| D4: his revision is a new attempt and the original stays; a better version only after he tries or asks, with notes quoting him | `test_revisions` (4); eval `answer-rewrite-must-quote-the-original`; web "Repairing an earlier answer" (3) |
| E1: plans with checks that need running are rejected; a review without quotes is rejected; hint use shows in the feedback; nothing runs his code | `test_workshops` (8); evals `workshop-*` (4) |
| E2: Workshops screen at 768 to 1440 px and with the keyboard | Browser acceptance above; web `Workshops.test.tsx` (4) |
| F1: at most two a day; a changed goal cancels the job before it spends anything; nothing for a paused goal | `test_preparation` (first four); web `Prepared.test.tsx` |
| F2: every figure matches its records; disputed scores left out; nothing predicts a result | `test_lookback` (2); web `LookBacks.test.tsx` |
| F3: a few lines on return: where he left off, parked items, what is due, what was prepared | `test_returning_after_a_break_shows_a_short_brief`; web `Prepared.test.tsx` |
| F4: voices change tone only; the interviewer stays neutral | `test_a_voice_changes_tone_only_and_never_the_interviewer`, `test_he_picks_a_voice_from_the_short_list`; eval `voice-changes-tone-only`; web `Voice.test.tsx` |
| G1: retrieval check | `test_retrieval_check` (2); see below |

## Retrieval check (G1)

`evals/v3/retrieval.py` loads four short notes (collections, Spring transactions,
algorithms, Kafka) and asks 16 questions a learner would ask, three of them in words the
notes don't use.

On the first run the right section came first for only **3 of 16** questions. The cause was
a V1 bug in `RetrievalService._search`: SQLite's bm25 score is more negative for a better
match, and the code turned a stronger match into a *smaller* score, so within a tier the
best passage was ranked last. With that fixed, the right section comes first for **15 of
16** and is in the top three for all 16. The one miss is a question in entirely different
words ("keep entries in the sequence they were added"), which word search can't connect to
"insertion order".

So there is no case for embeddings yet. The check should be rerun on his own notes
(`--library` and `--questions`) before deciding; that would also settle semantic duplicate
matching for interview questions.

## Migrations

V3 added schema steps 700 to 713, 720, and 730 to 732. The plan had numbered the workshop
step 702; it became 720 because 702 was used for the recall columns.

| Step | What |
| --- | --- |
| 700 | misconceptions and their evidence |
| 701 | exercises |
| 702 | adaptive recall columns |
| 710, 711, 712 | thread intentions and parked tangents; explanation preferences; decisions |
| 713 | `attempts.revises_id` and the assistant's better versions |
| 720 | workshops, steps and submissions |
| 730, 731, 732 | background preparations; look-backs; the voice setting |

## Not done yet, and why

| Item | Why | What it needs |
| --- | --- | --- |
| Live runs of the 15 V3 eval cases | No evaluation budget is approved and no live model is configured | Abhishek approves a small budget; the judge questions are written and waiting |
| Retrieval check on his own notes | His notes aren't in this container | Run `python -m evals.v3.retrieval --library <notes> --questions <file>` on the Mac |
| Real cost of background preparation | Needs live calls | Watch the daily cap for a week with preparation on |

## Known limitations

- Workshop submissions are reviewed by reading only. A check like "handles 1,000 requests a
  second" can't be confirmed, so such checks are rejected rather than guessed at.
- A preparation is a reference from his library or the next exercise for an open mistake.
  Study-guide sections are not prepared in the background yet.
- Word search misses questions phrased very differently from his notes (see G1).
