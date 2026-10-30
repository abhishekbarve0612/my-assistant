# Companion whole-loop mechanical evidence

Date: 30 October 2026. Plans: A7, B5 and C5 of the owner-approved companion package. This records synthetic integration checks in `/private/tmp/my-assistant-companion-resume`, branch `codex/companion-evolution`. It is a focused checkpoint, not complete release acceptance or evidence of improved human learning.

## Conditions and boundaries

All data is created in pytest temporary directories or the CLI drill's disposable directory. Tests use authenticated local FastAPI routes, SQLite services, the worker's claim/finish/publication path, and new application instances against the saved database. Model responses are authored local fakes. No provider API is contacted, no personal data or original application checkout is read or modified, and no credentials are needed. Neither the frozen 12 prompts in `evals/companion/scenarios.json` nor the existing feel cases were changed. These additional tests observe feature actions; they do not replace those conversation inputs or the separate live-quality gate.

## Observed journeys

`tests/test_companion_learning_flow.py` contains three integration tests:

- A stuck episode selects a smaller example while preserving the Learn return point. An actual hinted HTTP submission produces one saved answer, its hint count, supporting source, and rule feedback. Repeating the request retains the same result and does not create another attempt. The lesson checkpoint consumes that saved assessment. A teaching overlay cites the attempt and remains attached to its exact note revision; appending a revision leaves the new revision without that overlay.
- Guided success offers a fresh authored reviewed sibling as an optional independent attempt. A correct unaided sibling produces independent-in-session evidence. After an application restart and two simulated days, the planner recommends a revisit. Passage of time alone leaves delayed evidence at zero. Only a new persisted later submission adds delayed evidence. Repeating the disclosed sibling is review of a known answer, rather than fresh transfer evidence.
- With no model, an explanation can still be saved for explicitly ungraded self-review. A one-microdollar synthetic budget refuses generated activity preparation before dispatch, preserves earlier work, and allows recovery through an authored activity. A separate source-deletion test claims a real review job, deletes its supporting source, then attempts late publication through the registered handler and JobService. Publication cannot succeed and no late feedback is saved; the activity is unavailable. This exercises the running-job publication boundary without waiting on or calling a provider.

`tests/test_visual_learning_flow.py` runs the visual journey twice, once for a hint and once for a revealed answer. A topic opens an authored board, advances its scene, rejects a stale callback, saves a prediction, enters a mission checkpoint and records assistance. A restart restores the paused mission and current board. Resume, submission and deterministic choices produce a debrief linked to the saved attempt, with explicit fictional limitations. A later new mission run keeps the known-answer exposure. Board reads/restart, mission choices and checked submissions create zero model dispatches, model-call rows or activity jobs.

`tests/test_personal_companion_flow.py` contains three integration tests:

- A habit proposal is accepted, receives a blocked self-report, offers a smaller change as a separate proposal, and pauses. Ten skipped simulated days create neither reminders nor accumulated debt; restart retains the pause, check-in and pending proposal. A memory explanation exposes its owner-statement basis. HTTP correction clears an obsolete parent and derived claim before the next actual conversation request is packed. Learning-role context excludes the personal habit and corrected personal memory.
- A rehearsal enters through the ordinary streamed-turn API with the expected rehearsal revision. Its fictional reminder/memory claim receives no tools, forced state-changing calls are denied, and stop ends the binding. Replaying the accepted request returns its existing turn; a new ordinary continuation in the bound thread is rejected. Reminder, memory, reflection and action tables remain unchanged. The next ordinary personal conversation and conversation search exclude the simulation claim. A subsequent explicit owner action can save a real reflection outside the rehearsal.
- A synthetic cross-feature export contains the activity, attempt context, exact overlay, board, mission, habit, check-in and rehearsal IDs. Deleting a teaching source scrubs its active activity/board/overlay while preserving unrelated catalog mission and personal work. Deleting the learning and personal workspaces removes the new record families. Restoring a backup into the disposable data directory and composing new services recovers the coherent saved records and linked check-in, with no foreign-key violations. Normal deletion also works after restore. Existing exported/backup copies are intentional snapshots; source deletion is not claimed to erase separately retained archives.

## Commands and results

From `/private/tmp/my-assistant-companion-resume`:

```sh
PYTHONPATH=/private/tmp/my-assistant-companion-resume/src UV_CACHE_DIR=/tmp/companion-uv-cache uv run --no-sync pytest -q tests/test_companion_learning_flow.py tests/test_visual_learning_flow.py tests/test_personal_companion_flow.py
```

Observed on the final focused run: **8 passed in 3.47s**. The extra visual case is the hint/reveal parameterization. Initial test-authoring failures were corrected fixture assumptions (explicit owner origin for owner-statement memory and the conversation model slot for grading), not production fixes. The visual evidence query uses attempt IDs explicitly rather than relying on SQL row order.

```sh
PYTHONPATH=/private/tmp/my-assistant-companion-resume/src UV_CACHE_DIR=/tmp/companion-uv-cache uv run --no-sync ruff check tests/test_companion_learning_flow.py tests/test_visual_learning_flow.py tests/test_personal_companion_flow.py
```

Observed: **All checks passed**. The full-repository lint, backend suite and frontend checks belong to the parent release run.

The existing CLI drill was inspected before execution: it creates a new temporary data directory, forces demo provider mode, creates only an authored note/action, invokes local backup/restore, and checks restored content and health. The checkout had no `.env`; the drill ran from `/private/tmp` with a cleared inherited environment:

```sh
env -i PATH="$PATH" PYTHONPATH=/private/tmp/my-assistant-companion-resume/src UV_CACHE_DIR=/tmp/companion-uv-cache uv run --no-sync --project /private/tmp/my-assistant-companion-resume python /private/tmp/my-assistant-companion-resume/scripts/backup-drill.py
```

Observed: **drill passed**, with data and both verified backup copies in `/tmp/assistant-drill-b6iaowdi/data`. This CLI smoke check complements the companion-specific export/restore test; the smoke script itself seeds only the original note/action records.

## Gates still separate

This checkpoint does not claim full-suite/build/browser acceptance, measured 12-node browser interaction latency, live provider cost or response latency, human teaching usefulness, next-day unaided learning benefit, or independent final implementation review. The parent release run must record the whole-app checks and browser evidence. A numeric owner-approved provider cap and human review remain required for live teaching-quality evaluation. Capabilities remain separately controlled; passing these focused tests does not itself authorize default enablement.
