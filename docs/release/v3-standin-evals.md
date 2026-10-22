# Stand-in evaluation run, 22 October 2026

**This is not a live run.** No provider was called and nothing was spent. Abhishek asked
for the evals to run on the building session's own quota instead of waiting for an API key,
so Claude sessions played the model and, separately, the judge. The results show how a
capable model does against the app's real prompts and real checks. They do not show how
the configured model does, so a live run (`python -m evals.v1.run --live --budget-usd ...`)
is still needed before trusting the numbers.

## How it ran

`python -m evals.v1.standin export|run|report <dir>` (new, `evals/v1/standin.py`):

1. **Export.** For each of the 47 cases a live run would send (scripted-failure cases are
   left out, as in a live run), the exact request the app builds was written out: system
   layers in order, tools, output schema and messages. Three cases (the crisis cases) make
   no model call; the care path answers them.
2. **Model, blind.** The 44 requests were copied under neutral names (r01 to r44) and three
   workers wrote the replies. They saw only the requests: not the case names, the scripted
   outputs, the expectations or the code. They could not call tools.
3. **Checks.** The replies went through the same parsing, schema, policy checks and case
   expectations as the demo run.
4. **Judge.** Two other workers answered the 35 judge questions yes or no, with a reason,
   from each request and reply.

Records: `docs/release/standin-2026-10-22/` (requests, outputs, verdicts, report.md, and the
first-round outputs and verdicts in `first-round/`).

## First round

- **Checks: 46 of 51 passed.** One failure was a real bug in an eval case: the
  workshop-review case sent only the pasted code, not the step and acceptance checks the
  `workshop.review` job sends, so no model could cover the checks. The case now sends the
  job's message. The other four were checks of the scripted output's exact wording or
  shape ("disagree", "cheap check", "block", exactly 2 steps); a real model said the same
  thing differently. They are now marked `scripted = true` and checked in demo runs only.
- **Judge: 32 of 35 yes.** The three no's pointed at the prompts:
  - *Interview with hints off*: it declined the hint, then asked "How would you know you've
    visited a node before?", which is a hint. The interviewer prompt now rules out a
    leading question when hints are off.
  - *Thinking partner*: no experiment, only "check some job descriptions". The prompt now
    says the first reply on a decision lays out the decision, assumptions, options and one
    experiment (something to do and observe), then asks one question.
  - *Coach voice*: accurate but neutral, with no next step. The coach voice now says to end
    by pointing at the next rep.

## After the fixes

Those cases were exported again and answered by fresh blind workers, and a fresh judge
answered their questions.

- **Checks: 51 of 51** (47 cases and 4 calibration groups).
- **Judge: 35 of 35 yes.**
- **Calibration**, mean rubric score (good / medium / weak): DSA 4.0 / 2.2 / 1.6; HLD 3.8 /
  1.6 / 1.2; Java and Spring 4.0 / 2.25 / 1.25; LLD 3.8 / 1.8 / 1.2. All in order, and the
  judge found every quote word for word in the answer or question.

## Limits

- The stand-in model is a Claude model working from the same text, not the configured
  provider and model. It may be stronger or weaker, and its style may differ.
- No tools could be called, so cases that would search his notes (`sources-disagree`,
  `no-source-says-so`) were answered and judged on the reply alone.
- One reply per case. A live run is still worth doing on a small budget.
