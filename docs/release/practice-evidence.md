# Project tasks: evidence (2026-10-24)

Plan: https://claude.ai/artifact/DLLWMq6RrwBaJJNTcRLgzs (copy in
`docs/superpowers/plans/2026-10-24-project-builder.html`), plan v4, approved "go" with every
recommended decision (D1-D7, naive versions as replacement files, a version stamp per task).
Backend only; the Practice page is handed to Codex in
`docs/build/2026-10-23-agent-quality-frontend-handoff.md` section 15. Tested in demo mode
(fake models only).

## What was built

| Part | What | Where |
|---|---|---|
| Originals | Bazaar: Spring Boot 4.1 shop, 11 modules (users, catalog, cart, pricing, payments, orders, inventory, notifications, checkout, gateway, cache), about 100 files. CityPass: plain Java 21, 7 modules (parking, shows, rides, rooms, split, lifts, alerts) and a `Main` that runs each. Basic behaviour, no tests, edge cases left out on purpose and listed per module | `practice/bazaar/code`, `practice/citypass/code` |
| Cards | One per module: scope (path prefixes), what it reads from elsewhere, reading order, patterns shown, left-out ideas, and its tasks. 45 tasks: 27 Bazaar, 18 CityPass; kinds build, refactor, extend; each step has 3 hints (nudge, pointer, worked step) and 1-6 review checks | `practice/*/modules/*.json`, `practice/*/project.json` |
| Naive versions | Replacement files for refactor and extend tasks (if/else coupons, payment switch, order status switch, HashMap check-then-act stock, god-method checkout, unlocked seat booking, list-scan calendar, split switch, lift mode switch, and so on) | `practice/*/variants/<task>/` |
| Task engine | Blank a method (by name, class, nth; comments and strings masked), remove a file, cut a snippet, or swap in a variant, applied to a copy; the original is only read. Each step's reference is the original code it took out. A task records `written_for` (a hash of the files it touches and its variants); `practice-check` reports stale tasks and edits that no longer apply, `practice-stamp` records the new version | `src/assistant/practice/java.py`, `catalog.py`, `prepare.py`, `__main__.py` |
| Sessions | Start: starter folder under `~/practice` (git-committed, TASK.md, `.practice.json`), a workshop with the task's steps, hints and hidden reference, and a watched IDE link with its tutor chat. One open at a time; idempotent by request; end keeps the folder. A finished workshop finishes the session | `practice/service.py`, migration 1080, `learning/workshops.py` (`create_prepared`) |
| Reviews | The workshop review, unchanged, plus a private block: review only files in scope, don't ask for tests or left-out edge cases, and the original code of this step to compare against, never to quote. Its quote check still only accepts his own code | `learning/workshops.py` (`REVIEW_EXTRAS`), `practice/service.py` (`review_extra`) |
| Chat | Tools `find_project_task` (tasks done in the last 14 days rank last), `start_project_task`, `tour_module`, `save_practice_wish` for study, tutor and coach. A project task's chat gets the scope, step, files changed outside the scope (mention once, don't review) and, when finished, its questions and left-out ideas. Other study chats get one line: the open task, or one task that fits an open misconception or a guide from the last week | `practice/tools.py`, `agent/tools.py`, `agent/context.py`, prompts `study.md`, `tutor.md` |
| Routes | `/api/v1/practice`: projects, modules, original files (read-only), task search, sessions (start, list, get, end), wishes | `practice/routes.py`, `app.py` |

## Checks run

- `uv run pytest`: 931 passed (15 new in `tests/test_practice.py`; the registered-tools list in
  `tests/test_agent_loop.py` updated).
- `uv run python -m evals.v1.run --demo`: 111/111 (3 new; `--practice` runs them alone): a
  different but sound solution is met, a closed-interval overlap is caught, and a review that
  quotes the private original instead of his code is rejected.
- `uv run python -m assistant practice-check`: all 45 tasks fit their code.
- Both originals compile (`./gradlew compileJava`); Bazaar was also run and exercised by curl
  (search, validation errors, cart, checkout with SAVE10 and GOLD, idempotent replay, a failed
  card releasing stock, cache hits, the 429 after five checkouts, email and SMS logs). CityPass
  `Main` output checked by hand.
- Every one of the 45 starters was prepared and compiled. All build tasks that only blank
  methods, and every refactor starter but `citypass.split.strategy`, compile as handed over.
  Starters that remove a class compile once he writes it (as TASK.md says);
  `citypass.split.strategy` and `citypass.parking.ev` say in their brief that `Main` compiles
  again when the task is done.
- `ruff check` and `ruff format --check` on src, tests and evals: clean.

## Cost

A step check sends the step's files, the checks and that step's original code: about 2,200
tokens per task at the median, 5,600 at most (`bazaar.orders.state`). On Sonnet that is about
$0.01-0.03 of reviews per task; with a handful of tutor turns a whole task should stay around
$0.10-0.20, well under the $1 ceiling. No model writes or plans a task.

## Not verified here

- Live models: the review wording against a private reference, and how the tutor keeps to the
  scope, need a live run (the three practice eval cases are ready for `--live`).
- On the Mac: compiling a starter with his Java, and the watched folder picking up saves.
- The Practice page: Codex builds it from handoff section 15.
