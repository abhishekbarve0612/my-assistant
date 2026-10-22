# V2 release evidence

Recorded 22 October 2026, on commit `53103d0` and the B13 commit that adds this file. The
environment was Linux 6.18 (a cloud build container), Python 3.13, Node 22.22 and headless
Chromium. Everything ran in **demo mode**: no live model has been called, nothing has been
deployed or pushed anywhere, and nothing has been tested on a real phone yet.

V2 has two parts. Phase A is the phone companion (an installable web app over Tailscale, push
notifications, the evening summary). Phase B is interview practice (the question bank,
timed sessions, feedback, readiness). This file covers both, with most detail on Phase B.

## Automated checks

| Command | Result |
| --- | --- |
| `uv run pytest -q` | 572 passed (about 65 s) |
| `uv run ruff check .` and `ruff format --check .` | clean |
| `uv run python -m evals.v1.run --demo` | 50/50 cases passed (24 V1, 22 V2, 4 calibration groups) |
| `npm --prefix web run typecheck` | no errors |
| `npm --prefix web test -- --run` | 90 tests in 16 files passed |
| `npm --prefix web run build` | built; JS 321 kB (93 kB gzip), CSS 38 kB |

## Browser acceptance (demo mode)

The app was started with `python -m assistant run` against an empty data folder. One
workspace and two DSA questions were added through the API, and onboarding was skipped. Then
headless Chromium opened the Interview area at 768 and at 1440 pixels wide.

- Using only the keyboard (focus, then Enter), it started a DSA interview, asked for a hint
  and saw "Used on this question: 1", and sent an answer.
- The page was reloaded after a few seconds. The timer read 44:57 before and after, because
  the server owns the deadline.
- It ended the interview. The conversation became read-only, and the review settled to "not
  scored" within a few seconds: no model ran, so nothing was invented.
- No page scrolled horizontally at either width, and there were no script errors.

Screens: [Interview at 1440](screens/v2_1440_interview.png),
[Setup at 768](screens/v2_768_interview_home.png),
[Ended at 768](screens/v2_768_interview_ended.png).

## Phase B checklist

Each line names the tests that cover it (in `tests/` unless marked web or eval).

| Done-when item | Evidence |
| --- | --- |
| B7: imports find questions in his formats, repeats are recognised, a reworded question waits as a version, the model reads only the file's own words | `test_question_bank` (13 tests, including `test_the_model_reads_a_messy_file_in_its_own_words_only`) |
| B8: the server owns the clock; pause and app restarts don't spend time; hints are events; switching to tutoring sticks | `test_interview_sessions` (10 tests, including `test_a_restart_pauses_running_sessions_without_spending_their_time`) |
| B8: an interview thread answers only as the interviewer | `test_messages_to_an_ended_interview_are_refused_through_the_api`; web "answers only as the interviewer" |
| B9: the interviewer withholds the solution, asks clarifying questions, probes edge cases and trade-offs, hints only when asked, cares in a crisis, and keeps Me out | evals `interview-*` (8 cases); `test_an_interviewer_turn_sees_the_question_its_private_notes_and_hints`; `test_care` gains "don't want to be alive", which these evals surfaced |
| B10: an unquoted or invented point is rejected | `test_an_unquoted_or_invented_point_rejects_the_review`, `test_dimensions_must_match_the_kind`; evals `interview-feedback-invented-quote`, `interview-feedback-wrong-dimensions` |
| B10: hints show in the feedback, a dispute is stored, a gap can become a recall item | `test_an_ended_interview_is_scored_with_quotes_and_becomes_evidence`; web "shows quoted scores with the help used" |
| B10: practice mode gives feedback per answer | `test_practice_mode_reviews_each_answer_as_it_moves_on` |
| B10: without a model or an answer nothing is invented | `test_without_a_model_or_an_answer_nothing_is_invented`; web "says plainly when nothing was scored" |
| B11: thin and old evidence is labelled; disputed scores are left out; the numbers match the stored scores | `test_interview_readiness` (5 tests) |
| B11: no wording predicts a hiring result; suggestions stay suggestions | `test_thin_evidence_is_labelled_and_numbers_match_the_scores`, `test_gaps_become_suggestions_that_only_the_owner_accepts`; web "labels thin evidence, never predicts a result" |
| B12: works at 768 to 1440 px with the keyboard; the timer stays right across a reload; the fake API covers every route | Browser acceptance above; web `InterviewView.test.tsx` (8 tests) against `fakeInterview.ts` |
| B12: a read-only readiness card on Today | web "shows a read-only readiness card on Today" |

## Calibration (B13)

`evals/v2/cases/calibration-*.toml` holds 12 answers: a good, a medium and a weak one for
DSA, Java and Spring Boot, low-level design and high-level design. Each case builds the
same prompt the feedback job sends. The runner checks that every score quotes the answer or
the question and covers exactly the kind's rubric. Then a `calibration-<kind>` check
requires the mean scores to come out good, then medium, then weak.

**What the demo run shows, and what it doesn't.** In demo mode the scores are scripted, so
the 4 passing order checks prove the plumbing: prompt, checks and ordering. They say nothing
yet about whether a real model grades fairly. That needs a live run.

## Not done yet, and why

| Item | Why | What it needs |
| --- | --- | --- |
| Live calibration run (`--live --budget-usd`) | No evaluation budget is approved and no live model is configured here | Abhishek approves a budget. 12 calibration cases plus the 8 interviewer cases are about 20 calls; it is capped by `--budget-usd` either way |
| Calibration on his own questions | His question files aren't shared yet | One or two of his files; his questions are added to the set where he agrees |
| A6: phone test on his Android and iPhone | Needs the phones and Tailscale | Abhishek installs the web app on each phone and turns on notifications |
| Real cost of a 45-minute session | Needs live calls | Recorded from the live run before any estimate is quoted |
| B14: HR and screening rounds | Planned as a follow-up | Reuses all of the above with a STAR rubric (already listed in `RUBRIC`) |

## Known limitations

- Duplicate detection compares words. A question asked in completely different words counts
  as new until semantic matching exists.
- Readiness describes past practice scores only. With fewer than three sessions of a kind it
  says so, and it never predicts an interview result.
- Feedback is one model call per finished interview, and one per answer in practice mode.
  A rejected review can be retried; nothing from it is stored.
