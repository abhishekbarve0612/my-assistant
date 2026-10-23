# V1 build workstreams

## Current coordination — 23 October 2026

Codex has claimed **model-configuration frontend UI/UX** at the owner's request. Backend model configuration and voice mechanics remain with the Anthropic workstream; voice/composer frontend ownership requires separate coordination. See [the ownership boundary and handoff](2026-10-23-model-settings-frontend-handoff.md). The Anthropic workstream has [acknowledged this ownership](2026-10-23-backend-reply-to-codex.md). The model-settings frontend is now implemented and tested; see [the Codex implementation handoff](2026-10-23-codex-model-settings-implementation.md). Backend revision `871bacf` and `docs/operations/models.md` are still missing locally, so live response compatibility remains unverified. The V1 build instructions below are historical context.

Codex also completed a frontend recovery/usability pass while Anthropic was paused: conversation persistence and dictation, reading/copy/cost feedback, navigation, spending/calendar recovery, reachable memory/data controls, and library error handling. No backend, provider or native voice mechanics changed. The cumulative handoff is [the frontend completion record](2026-10-23-codex-frontend-completion.md); use it as the current frontend status instead of earlier known-failure notes.

The [Settings and chat follow-up](2026-10-23-codex-settings-followup.md) adds focused recovery links from paused chat, Settings section/history navigation, IME-safe composition, accessible composer errors and source-folder recovery. Latest verification is **188 frontend tests passing**, a successful production build, and zero strict design-audit findings. The cumulative patch now includes this follow-up; an incremental patch is available for work that already adopted the previous completion pass.

The [session-control and tab-continuity handoff](2026-10-23-codex-session-focus-handoff.md) is the newest frontend status: **198 tests passing across 48 files**, production build passing, and zero strict design-audit findings. Codex fixed session draft loss, read/error recovery and duplicate submissions, and preserved the selected chat/reply stream across workspace tabs while stopping hidden dictation. Backend and native voice ownership remain unchanged. Use the cumulative patch for all Codex work, or the documented increments for an already-partially-merged frontend.

The [reply-readability handoff](2026-10-23-codex-reply-readability-handoff.md) is now the latest frontend delivery: **204 tests passing across 49 files**, production build passing, strict design audit clean. It adds Markdown presentation and code-copy controls using a pinned Marked lexer and React rendering. Claude's reported new backend files still are not present in this checkout or the running backend schema; model/voice integration requires the actual local checkout path or source sync. No parallel backend implementation was started.

The 22-task plan (`docs/superpowers/plans/2026-10-22-v1-implementation.md`) is built in parallel
threads. Tasks 1–5 are the shared foundation and are done on `main`: config, identity and
loopback access, workspaces and settings, operation receipts, blobs, spending budgets and study
sessions, and the durable job queue. Each workstream below builds on that foundation inside its
own package boundary. The foundation thread merges every workstream, owns the shared files, and
syncs the result to Abhishek's Mac.

## Rules for every workstream

**Getting the code.** The only copy of the repository is a git bundle in project files.

```bash
git clone /mnt/project-files/my-assistant-git/my-assistant.bundle ~/my-assistant
cd ~/my-assistant && git checkout -b <your branch>
uv sync && (cd web && npm ci)
uv run pytest -q && uv run ruff check .   # must be green before you start
```

Read, in order: `README.md`, the spec (`docs/superpowers/specs/2026-10-22-personal-assistant-design.md`),
your tasks in the plan, and this file. Follow each task's five steps: tests first, see them fail,
implement, rerun, commit with the message the plan gives.

**Conventions.** Python 3.12+, FastAPI, SQLite through `assistant.core.db.Database`
(`read()` / `write()`; never hold a write transaction across model or network work). Every mutation
takes a `request_id` and goes through `assistant.core.receipts.apply_once` or an equivalent
uniqueness check. Every query is scoped by `ctx.owner_id`; another owner's record is `not_found`.
Errors are `DomainError(code, message)`; `assistant/app.py` maps codes to HTTP statuses. Use the
injected `Clock` (tests use `FrozenClock`; `assistant.core.clock.stamp()` for any timestamp you
compare in SQL). Routes take the owner from `assistant.identity.routes.Owner`, never from a body.
Mutating routes are already guarded (header `X-Assistant-Request: 1` and same-site Origin); test
clients must send that header. Ruff line length is 100. Match the comment density of existing code.

**Boundaries.**
- Create files only inside your own packages and tests (listed per workstream).
- Shared files you may touch with small, additive edits only: `src/assistant/app.py` (register your
  service on `app.state.services` and include your router), `src/assistant/config.py` (append new
  settings fields), and `pyproject.toml` / `uv.lock` (new dependencies). Register job handlers
  from your own module with `assistant.jobs.handlers.register`; don't edit `jobs/handlers.py`.
- `src/assistant/core/migrations.py`: append steps **only in your version range** (below). Never edit
  a step after committing it. Migrations apply any unapplied step in version order, so ranges can
  merge in any order.
- Do not change `core/`, `identity/`, `usage/`, `jobs/`, or `workspaces/`. If you need a change
  there, message the foundation thread with what and why, and work around it meanwhile.
- No GitHub pushes, pull requests, or writes to Abhishek's Mac. Abhishek approves any push first.

**Handing work back.** After each finished plan task (tests and ruff green, committed on your
branch), write a bundle and tell the foundation thread:

```bash
git bundle create /mnt/project-files/my-assistant-git/branches/<your branch>.bundle main..<your branch>
```

Rebase on the latest `main` bundle before starting each new task:
`git fetch /mnt/project-files/my-assistant-git/my-assistant.bundle main:main && git rebase main`.

## Wave 1 (start now, in parallel)

| Workstream | Branch | Plan tasks | Owns | Migration range |
| --- | --- | --- | --- | --- |
| A. Conversation engine | `ws-a-conversation` | 6, then 12 (loop, registry, Anthropic adapter) | `agent/`, `conversations/`, `web/src/api/stream.ts` | 100–199 |
| B. Library and sources | `ws-b-library` | 7, 8, 9 (without `agent/context.py`) | `library/` (beyond `blobs.py`), `sources/`, `retrieval/` | 200–299 |
| C. Coaching and reminders | `ws-c-coaching` | 10, then 16 | `coaching/`, `reminders/`, `calendar/` | 300–399 |
| D. Learning and continuity | `ws-d-learning` | 11, then the deterministic core of 15 | `learning/`, `continuity/`, `mentor/` | 400–499 |
| E. Web app | `ws-e-web` | 18, then 19–20 as APIs merge | `web/` (except `web/src/api/stream.ts` until A merges) | none |

### A. Conversation engine (Tasks 6 and 12)
Build the ModelPort contract (`agent/contracts.py`: ModelRequest with stable/slow/volatile
SystemBlocks and cache hints, model tier, `server_tools`; ModelEvent), the demo provider and legacy
wrappers over `src/chatty/providers`, then turns: persisted stream events with monotonic `seq`,
reconnect that replays stored events and never calls the provider again, stop, one running turn per
thread, request-ID dedupe. Paid calls must quote with `assistant.usage.pricing.quote`, reserve with
`BudgetService.reserve` on the current `StudySessions` session, and reconcile with `UsageOutcome`.
Then Task 12: the bounded agent loop, `ToolRegistry`, and the native Anthropic adapter. Register
tools only for services already on `main`; leave the rest as named TODOs for wave 2.

### B. Library and sources (Tasks 7, 8, 9)
The transactional nested library (folders, study guides, my notes; acyclic, one workspace; stable
`/library/notes/{id}` hrefs; revision-checked operations; sanitised isolated preview), using the
web-notes repo (`abhishekbarve0612/web-notes`, `catalog.mjs`, `files.mjs` and their tests) as the
behavioural reference. Then sources: uploads, HTML and PDF extraction, read-only source folders with
content-hash change detection (paths set only through the owner's settings route), and the Web
Notes reader. Then retrieval: SQLite FTS5 search scoped to a workspace, and citations that resolve
to stored locations or are rejected. `agent/context.py` belongs to A; expose what context packing
needs as service functions.

### C. Coaching and reminders (Tasks 10 and 16)
Goals, actions and personal to-dos with explicit transitions, daily commissions sized to declared
available minutes, and the weekly check-in, with deterministic drafts now (model proposals come in
wave 2). Then reminders: quiet hours 22:00–08:00, at most three action reminders a day, a single
catch-up card after the Mac sleeps, snooze/skip, in-app and browser channels, and a `CalendarPort`
with a fake and a Google implementation that writes only to a dedicated "Assistant" calendar.
Test Google against recorded/mocked HTTP; connecting the real account waits for Abhishek.

### D. Learning and continuity (Task 11, then 15's deterministic core)
Attempts, recall items on 1/3/7/21/60-day intervals, disputes, bookmarks (with a deterministic
`write_bookmark` fallback job, one per workspace used, when a study session closes), the About me
profile with proposals the owner confirms, and memory read/edit/delete. Personal records carry the
`personal` flag. Then the Me mentor's records and rules: routine items, opt-in nudge types,
suggestions with a smaller version that stop on request, and reflections. Model-driven onboarding and
suggestion wording wait for A's loop in wave 2.

### E. Web app (Task 18, then 19 and 20)
React 18 + TypeScript + Vite in `web/`. Start with the shell: login (only shown off loopback),
workspaces and threads, settings (delivery preferences, budgets), and typed API wrappers for routes
already on `main`. Build against the spec's §6 contracts with mocked responses for routes not yet
merged, and adopt real routes as workstreams merge. Accessibility and widths from spec §9 are
acceptance cases.

## Later waves (foundation thread schedules these)

- Wave 2, after A–D merge: A adds the remaining tools, `agent/context.py`, and Task 13 policies and
  evals; Task 14 (note review) and Task 17 (research) start once Task 13 policies exist; D finishes
  model-driven mentor parts; E continues with 19 and 20.
- Wave 3: Task 21 (lifecycle, backup, restore) and Task 22 (release evaluation) on the foundation
  thread.
