# V1 evaluations

Scripted cases for the assistant's behaviour: the tutor, coach and mentor roles, the
structured policies (daily proposals, feedback, repair, recall, bookmarks, suggestions), care
for crisis messages, and the separation of personal records from learning work.

```sh
uv run python -m evals.v1.run --demo                      # all cases, free, no network
uv run python -m evals.v1.run --demo --case daily         # cases whose name contains "daily"
uv run python -m evals.v1.run --live --budget-usd 0.50    # real models, capped at $0.50
```

Add `--json report.json` to either mode for per-case outcomes in a file.

## Demo mode

Each case scripts the model's output, so a demo run makes no model calls and costs nothing.
It checks what is deterministic: the prompt each policy builds (over every system layer),
the scripted output against the policy's schema and checks, and, for conversation cases, the
stored reply and whether the care path ran. Questions marked `judge` need a person reading
real model output, so demo runs list them as "judged live only".

The pytest suite runs every case in demo mode (`tests/test_evals.py`), so a broken case fails
the build.

## Live mode

A live run uses the configured providers (`ASSISTANT_PROVIDER_MODE` is forced to `live`; the
models and API key come from your environment or `.env`). It refuses to start unless:

- `--live` and `--budget-usd` are both given and the amount is above zero, and
- both model tiers are configured and have known prices.

Every case runs in its own throwaway data folder. The budget is enforced by the product's own
reserve-and-reconcile path: each case gets a session and daily limit equal to what is left of
the run's budget, so a call that might exceed it is refused before it is sent. When the budget
refuses a case, the remaining cases are listed as not run. A held amount whose usage never
arrived is counted as spent.

Live mode does not run cases that feed the validator a deliberately bad output (they test the
checker, not the model). For the rest it runs the same checks as demo mode, then prints each
`judge` question beside the model's output for you to review. Keep those judgments, the
reported cost, and latency separate from the pass/fail checks: a reply can pass every check and
still teach poorly.

The runner writes no transcripts beyond the case outputs it prints; nothing from your own data
folder is read, because each case starts from an empty one.

## Study Coach cases

`evals/coach/cases` holds the coach's reader, editor and evening check, each built from a
note that went wrong. A live run sends them through the coach's own model route, so set
`ASSISTANT_POLICY_MODELS` to the model you want to judge and compare runs:

```sh
uv run python -m evals.v1.run --live --budget-usd 0.20 --case review
```

## Writing a case

One TOML file per case in `cases/`. The shape is documented at the top of `run.py`. Tag cases
so `tests/test_evals.py` can check that each planned area stays covered.
