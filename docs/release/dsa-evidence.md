# DSA practice partner evidence

Recorded 24 October 2026, on the commit that adds this file (based on `df7184c`). The
environment was Linux 6.18 (a cloud build container) and Python 3.13. Everything ran in
**demo mode**: no live model has been called, LeetCode itself could not be reached from the
build container (its proxy refuses leetcode.com), and nothing has been pushed anywhere.

The build follows the approved plan, `docs/superpowers/plans/2026-10-24-dsa-practice-partner.html`
(artifact https://claude.ai/artifact/Y5GH2E8Y3D6ixW5CHLRZSo, version 2, approved 24 October
with pen-and-paper rounds added). The web UI is Codex's, from section 12 of
`docs/build/2026-10-23-agent-quality-frontend-handoff.md`.

## Automated checks

| Command | Result |
| --- | --- |
| `uv run pytest -q` | 861 passed (819 before, plus 31 in `tests/test_dsa.py` and updated policy and tool tests) |
| `uv run ruff check .` and `ruff format --check .` | clean |
| `uv run python -m evals.v1.run --demo` | 98/98 cases passed |
| `uv run python -m evals.v1.run --demo --dsa` | 11/11 cases passed |
| `uv run python -m assistant leetcode-check 485` | "Failed (unreachable)" in the container, as expected |

## What the tests cover

- **Fetching.** A fake LeetCode (`httpx.MockTransport`) serves the problem list and the
  GraphQL answer from `tests/fixtures/leetcode/`. Tests cover number, link and name lookups,
  the saved copy being reused, premium problems refused before any fetch, 403/429 treated as a
  block with a one-hour back-off, the daily limit, an unreachable fetch retried once, and a
  memory stand-in replaced by the real problem later.
- **Fallbacks.** A captured LeetCode page (`captured-485.txt`) and a pasted statement become
  the same problem, with the page furniture stripped and `10^5` restored where the superscript
  was lost.
- **Budget.** Constraint lines give the exact size, the classes that fit (2×10^8 steps a
  second), the usual target, and notes for int overflow, negatives, empty input and grids.
- **Sessions.** Steps move in order; missed key points must exist in the answer key; hint
  rungs must be on their ladder; flags only in interviews, and real-style flags stay hidden
  until the end; a judgement must quote the owner's own words; suggested cases and what the
  owner found are recorded; ending schedules re-solves at 3, 10 and 30 days and queues the
  recap.
- **Recap.** Without a model the recap is built from the events; with the fake model its
  marks must quote the owner, and its recall questions land in the recall queue.

## Demo evals (`evals/dsa/cases/`)

The scripted model plays the tutor or interviewer; the checks look at the tool calls and the
rows written. Cases: the answer key quotes only real constraints; the interviewer flags a jump
to code; real style waits; judgements must quote the owner; pen and paper; recap marks quote
the owner; a study thread can open problems; the tutor asks before telling; the tutor helps
break buggy code; the tutor keeps the better approach back; right answer, wrong reasoning.

## Still needing Abhishek

- Run `uv run python -m assistant leetcode-check 485` on the Mac to confirm LeetCode answers
  from there (the endpoints are unverified live).
- A live run of the DSA eval set (`--live --dsa --budget-usd 1`), which demo mode can't judge.
- Codex builds the DSA page and practice-thread panel from handoff section 12.
