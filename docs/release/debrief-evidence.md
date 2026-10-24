# Daily debrief: evidence (2026-10-24)

Plan: https://claude.ai/artifact/CyDDd2ZNWzWMXebM515MdF (approved "go", all 10 decisions as
recommended). Backend only; UI handoff in `docs/build/2026-10-23-agent-quality-frontend-handoff.md`
section 13. Tested in demo mode (fake models only).

## What was built

| Phase | What | Where |
|---|---|---|
| R1 | Feedback log: one reader per source (interview scores 1-2 and 4, note marks, exercises, recall, resolved misconceptions, workshops, lab predictions, DSA flags/checks/skips/hints/accepted solves/recap) with habit keys shared across DSA and interviews | `debrief/evidence.py`, `debrief/topics.py` |
| R2 | Pattern check: repeat, weak, better, went well, slipping, hard day, thin topics | `debrief/patterns.py` |
| R3 | Debrief record (migration 1060), `debrief.tick` every 10 min after `write_after`, `debrief.write` job, template wording, tasks into the day plan, Telegram lines | `debrief/service.py`, `debrief/jobs.py`, `debrief/tasks.py`, `features.py` |
| R4 | `debrief` policy (light tier) with checks: unknown ids, repeats with one record, praise without its quote or with invented quotes, dropped main task, added tasks, banned wording | `debrief/writer.py`, `agent/policies.py`, `agent/prompts/debrief.md` |
| R5 | Not right, not now, too much / too soft / too harsh, settings, three-morning repeat suppression, weak-topic task rotation | `debrief/service.py`, `debrief/tasks.py` |
| R6 | DSA reader (in R1), handoff section 13, this doc, 7 eval cases | `evals/debrief/cases` |

## Checks run

- `uv run pytest`: 891 passed (22 new in `tests/test_debrief.py` and
  `tests/test_debrief_routes.py`, plus the 7 eval cases run by `tests/test_evals.py`).
- `uv run python -m evals.v1.run --demo`: 105/105 (the 7 debrief cases are in the default set;
  `--debrief` runs them alone).
- `uv run ruff check src tests` and `ruff format --check`: clean.

## Rules worth knowing

- A day with no practice gets no debrief (`state: skipped`), and no message.
- A repeat needs two records on two different problems or questions within 21 days, the latest
  within 7. A topic needs three different items before it can look weak.
- A repeat whose records all sit inside one weak topic is folded into the topic; habits and
  confirmed mistakes stay separate.
- Tasks fit the day's weekly minutes; zero minutes means none; a hard day (no strengths,
  mistakes on two or more items) means one. Without weekly minutes set, tasks stay on the
  card (`card_only`).
- The model only rewords. If its answer fails the checks (after the one repair round), or the
  budget refuses it, the template stays and `reason` says so.
- Personal (Me) workspaces and personal recall items are never read.

## Changed from the plan

- The plan said the debrief would queue the old `daily_proposal` job. It places its tasks
  through `DailyPlanner.save` directly instead (the same path `daily_proposal` used), so
  there is still one planner. `daily_proposal` stays unqueued, as before.
- The coach role does not see the latest debrief in its context yet.
- Plain attempt feedback only counts once it is evidence for a misconception he accepted,
  because the stored text doesn't say whether it was a mistake.

## Still needs Abhishek

- A live run: `uv run python -m evals.v1.run --live --debrief --budget-usd 0.30` judges tone.
- Weekly minutes in About me, so tasks land in the plan rather than on the card.
- Codex: the Today card and controls from handoff section 13.
