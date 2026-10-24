# IDE link: evidence (2026-10-24)

Plan: https://claude.ai/artifact/MtUotTfy4guoezg6BEKcyY (copy in
`docs/superpowers/plans/2026-10-24-ide-link.html`), approved "go" with all ten
recommendations. Backend and the VS Code/Cursor extension are built; the web app screens are
handed to Codex in `docs/build/2026-10-23-agent-quality-frontend-handoff.md` section 14.
Tested in demo mode (fake models only) and with a stand-in editor, not in a real VS Code.

## What was built

| Phase | What | Where |
|---|---|---|
| E1 | Editors paired with a one-time code (key hashed, revocable), folders linked to a workshop, DSA session, interview or study chat, file sync with the never-sent list checked again on arrival, 20 versions per file plus the baseline, errors list, read-only tools (`ide_files`, `ide_read_file`, `ide_diff`) offered only on a linked thread, a context block (files, step files, errors, the open file around the cursor) | `ide/service.py`, `ide/files.py`, `ide/tools.py`, `ide/routes.py`, migration 1070, `agent/loop.py`, `agent/context.py` |
| E2 | VS Code/Cursor extension: pair, link with a confirmation, status bar, save and idle sync of the open file (unsaved), errors, pause/unlink, side panel (step, files ticked, last check, nudge, chat with streamed replies), "check this class" links, notes on lines as hints, AI-completion warning, read-only guard | `ide-extension/` |
| E3 | Checks through the existing reviews: a workshop check is a workshop submission (the step's files, or what changed) and its quotes are placed back on lines; a DSA check records the code and asks the tutor; a study chat gets the code in the message. Workshop steps can name files to create (planner prompt and owner steps) | `ide/actions.py`, `learning/workshops.py`, `agent/prompts/workshop_plan.md` |
| E4 | Stuck signals worked out in the editor (idle after work, same error over three saves, rewriting the same lines), offers decided by the app (never in interviews, one open, ten minutes apart, hourly cap, back-off after two ignored), the `ide_nudge` policy on the light tier with a no-code check and a plain question without a model | `ide/nudges.py`, `ide-extension/lib/signals.js`, `agent/prompts/ide_nudge.md` |
| E5 | Interviews: LLD shared as you go, DSA seen at the end (the code goes into the transcript when he says he's done, so feedback can quote it), long pastes noted as facts | `ide/service.py`, `ide/actions.py`, `ide/nudges.py` |
| E6 | Watched folders for Zed, IntelliJ and others (saved files, polled every 4 s by the worker, symlinks out never followed) and retention (file text dropped `keep_days` after a link ends) | `ide/watch.py` |

## Checks run

- `uv run pytest`: 916 passed (21 new in `tests/test_ide.py`, one in `tests/test_agent_loop.py`
  for tool hiding, plus updated policy and table lists).
- `uv run python -m evals.v1.run --demo`: 108/108 (3 new IDE cases; `--ide` runs them alone).
- `node --test ide-extension/test/`: 17 passed (filter parity with the app's list, stuck
  signals, the client including the streamed reply, the read-only guard, manifest commands).
- `ide-extension/scripts/e2e.js` against a real app on port 8765 with a stand-in editor:
  pair, link, initial sync (`.env` and a `.gitignore`d folder left out), a new file ticked off,
  a save with changed text, an editor error, check step (a two-file workshop submission),
  pause (a later save is not kept), unlink. Passed.
- The side panel rendered in Chromium with a sample state (screenshot checked; no script
  errors; the nudge button posts its answer).
- `ruff check` and `ruff format --check` on src, tests and evals: clean.

## Not verified here

- A real VS Code or Cursor: the container can't download VS Code, so the extension ran only
  against the stand-in. Install the `.vsix` on the Mac and try one workshop step.
- Live models: the nudge wording and how reviews read multi-file submissions need a live run.
- The JSON-schema `files` field on workshop plans is optional (not in `required`); confirm a
  live plan comes back valid.
- Stuck thresholds (5 minutes, three saves, two rewrites) are first guesses to tune after a
  week of real use.
