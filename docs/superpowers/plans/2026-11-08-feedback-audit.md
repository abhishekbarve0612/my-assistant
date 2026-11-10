# Conversation Feedback Audit Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Add an on-demand, incremental conversation audit with personal instructions, an app improvement backlog, bounded diagnosis, and durable inbox summaries.

**Architecture:** One owner-visible run snapshots eligible turns; bounded child jobs analyze one thread at a time. SQLite stores source generations, coverage, results and review states. The existing worker, background models, tracing, spending admission, authentication and React controls remain canonical.

**Tech Stack:** Python/FastAPI/SQLite/Pydantic, existing ModelPort and JobService, React/TypeScript/Vitest.

**Spec:** `docs/superpowers/specs/2026-11-08-feedback-audit-design.md` (approved; owner explicitly requested implementation).

## Global Constraints

- No automatic settings/prompt changes, external messaging, public feature board, historical tool replay, or live paid evaluation.
- Separate workspaces and personal contexts; all evidence references must belong to the analyzed scope.
- Routine audit-version upgrades preserve coverage; historical rescan requires explicit selection.
- Paid calls require a positive explicit run allowance plus existing session/day budgets; missing usage remains unknown.
- Findings and coverage publish atomically after source/cancellation/lease rechecks. Uncertain dispatches require reconciliation, never blind retry.
- Preserve unrelated owner changes in hosting, phone, render configuration and app setup.

## Review Focus

- A running turn at the snapshot boundary must remain available to a later run (Task 1 tests).
- A late correction about a previous batch must cite prior context without counting it twice (Tasks 1–2 tests).
- An edited/deleted source must invalidate suggestions and never be republished by a stale job (Tasks 1–3 tests).
- A prompt version upgrade or retry must not reread paid history or inflate recurrence (Tasks 1–3 tests).
- Refresh/network ambiguity while starting a run must not create duplicate work; copying a suggestion must not save it as a preference (Tasks 4–5 tests).

## File responsibilities

- New `src/assistant/audit/schema.py`: migration 1400, audit runs, units, coverage, evidence-backed findings and source-change tracking.
- New `src/assistant/audit/service.py`: authenticated run lifecycle, snapshot, incremental units, publication, grouping, review and summaries.
- New `src/assistant/audit/extraction.py`: bounded request, typed model output, provenance validation, recorded diagnostics and demo behavior.
- New `src/assistant/audit/jobs.py`: bounded model calls with run cap and existing worker leases; atomic child publication and continuation.
- New `src/assistant/audit/routes.py`: owner routes for status, start/resume/cancel, results and app review.
- Extend `core/migrations.py`, `features.py`, `app.py`, `lifecycle/tables.py` for migration, registration, API and data policy. Use database invalidation hooks for source edits/deletes; do not persist transcript text in queue payloads or job results.
- New `web/src/api/audit.ts`, `web/src/features/audit/AuditPanel.tsx`, `AuditInbox.tsx`: typed calls, Settings controls, results and generic Inbox summaries.
- Extend SettingsView and InboxView through existing deferred/shared components. Extend DESIGN.md with canonical ownership. No new shell or global instruction editor.
- New tests `tests/test_audit.py`, `tests/test_audit_jobs.py`, `tests/test_audit_routes.py`, and `web/src/features/audit/__tests__/AuditPanel.test.tsx`.

### Task 1: Durable source coverage and runs

Interfaces: `AuditService(db, clock).start(ctx, request_id, *, workspace_ids=None, cap_microusd=None, rescan=False) -> dict`; `list_runs(ctx) -> list[dict]`; `get(ctx, run_id) -> dict`. Internal units contain thread/turn identities and source fingerprints, never transcript snapshots. Source coverage is independent of audit version.

- [x] Write failing tests for snapshot boundaries, old-thread append, no-input completion, explicit rescan, duplicate starts and cross-owner scope.
- [x] Run `.venv/bin/pytest -q tests/test_audit.py`; confirm missing audit module fails.
- [x] Add migration/registration, deterministic snapshot and run service. Each bounded unit keeps at most four turns, two preceding turns as overlap, capped text with explicit truncation. Oversize turns must expose a coverage gap rather than claim full examination.
- [x] Add source-edit/delete invalidation that clears dependent findings/coverage and pending source generations; terminal turn status is part of generation validity. Invalidation is transactional and cannot leak text into receipts/jobs.
- [x] Run the Task 1 tests, lifecycle policy tests and migration checks.

### Task 2: Grounded extraction and two buckets

Interfaces: `make_request(conn, unit, model) -> (ModelRequest, input_context)`; `validate_output(text, input_context) -> list[dict]`; `publish(conn, unit, findings, now) -> None`. Personal/app memberships may share one occurrence. Recommendations fit 200 characters and retain workspace scope. Origins and recovery state use explicit enums.

- [x] Write failing tests for temporary versus lasting suggestions, exact evidence/quote validation, unsupported instruction scope, contradictory evidence, overlap duplicates, recovery updates and missing-context diagnoses.
- [x] Run `.venv/bin/pytest -q tests/test_audit.py tests/test_audit_jobs.py`; inspect expected failures.
- [x] Implement an extraction-only prompt and strict Pydantic model schema. Include bounded saved tool/trace metadata and existing scoped preferences; never reconstruct historical system prompts. Reject invalid references/quotes rather than salvage them as facts.
- [x] Store deterministic evidence identities and model-proposed grouping with provenance; reuse compatible existing finding IDs for recurring patterns and retain dismissed state. Diagnosis is unknown unless supported by saved records; model suggestions remain labeled.
- [x] Run the Task 2 tests. Demo mode reports an explicit preview/skipped result without claiming semantic history coverage.

### Task 3: Bounded worker execution and spending

Interfaces: registered `feedback_audit_unit` handler; `AuditService.resume(ctx, run_id, request_id, cap_microusd=None) -> dict`; `cancel(ctx, run_id, request_id) -> dict`; `review(ctx, finding_id, state, request_id) -> dict`.

- [x] Write failing worker tests for publication/coverage atomicity, no findings, stale generation, cancellation, cap exhaustion/resume, unknown billing, invalid output, no live model and multiple worker ownership.
- [x] Run `.venv/bin/pytest -q tests/test_audit_jobs.py`; verify failures.
- [x] Implement one direct bounded call per child job using ModelPort, existing reserve/reconcile semantics and conservative cost bound. Do not use structured-call auto-repair, which could bypass the audit's allowance. Link reservation to the run and check cap before dispatch; calls serialize per owner/run.
- [x] Publish findings, coverage and next child atomically in JobService.finish; child results contain identifiers/counts only. Recover failed/uncertain child state into a resumable parent with explicit reconciliation block. Preserve committed units.
- [x] Build run/inbox summaries from database counts with one summary record per run; no final summary model call. Resume reuses uncovered snapshot units, with a new explicit additional allowance for paid continuation.
- [x] Run worker and relevant job/budget/lifecycle tests.

### Task 4: Authenticated API and integration

Interfaces: `GET /audits` (runs, generic summaries, model readiness); `POST /audits`; `GET /audits/{id}` (generic run detail); `GET /audits/{id}/findings?workspace_id=...` (scoped content); `POST /audits/{id}/resume|cancel|read`; `POST /audit-findings/{id}/review`. Mutation bodies require request IDs, forbid extra fields, and use integer micro-USD.

- [x] Write failing route tests for start/result, real worker wiring, validation, owner isolation, scope isolation, app review states, summary deduplication and copy-only preference behavior.
- [x] Run `.venv/bin/pytest -q tests/test_audit_routes.py`; inspect failures.
- [x] Add routes and register handler imports for both API and standalone worker. Use existing StudySessions at explicit start/resume for paid attribution; background batches do not extend foreground activity.
- [x] Register all new owner tables in lifecycle policy and verify deletion/forgetting/export behavior. Audit text is derived from messages only; forgetting unrelated inferred memory does not remove retained source messages, consistent with existing contracts.
- [x] Run route/integration/lifecycle tests.

### Task 5: Settings and Inbox workflow

Interfaces: typed `audit.ts` functions mirror Task 4. `AuditPanel` owns manual start, workspace selection, cap, live run status and scoped results. `AuditInbox` displays only generic per-run counts with read/open actions.

- [x] Write failing component tests for load/retry, explicit manual start, scope/cap validation, resume/cancel, polling cleanup, uncertain start reconciliation, scoped result reads, instruction copy and app review.
- [x] Run targeted Vitest file and inspect failures.
- [x] Reuse existing Button, Field, Notice, DeferredPanel and theme tokens; native workspace select, labeled fields, no native validation bubbles. Keep request identities on ambiguous mutation responses; check saved state before accepting another start. Do not persist private excerpts in browser storage.
- [x] Show source links, editable 200-character personal instructions and actual supported workspace-preference destination. No silent saving. Display unavailable destination for broader instructions. Group app findings by origin and expose review states.
- [x] Add generic Inbox summary and Settings anchor/deferred panel, update DESIGN.md, exercise narrow viewport/keyboard/empty/error/progress states in a disposable demo instance.
- [x] Add a 200-character free-text explanation preference form to the existing FocusPanel, using its current proposal then explicit confirmation flow; copying an audit instruction never saves it. Test the real paste destination.
- [x] Run component tests, typecheck and build.

### Task 6: Review, regressions and delivery

- [x] Run `.venv/bin/pytest -q`, `.venv/bin/ruff check src tests evals scripts`, frontend tests, typecheck/build and targeted browser workflow. Redirect lengthy output to task logs.
- [x] Obtain fresh independent implementation review against approved spec; fix substantiated issues and rerun affected checks.
- [x] Record release evidence, actual limitations and human semantic-quality evaluation still outstanding. Do not run a paid evaluation or scan the owner's data.
- [x] Deliver local changes with concise usage instructions. Do not commit unrelated user changes or deploy.

## Execution rulings and progress

- Owner explicitly approved the design and requested "add it". Proceed through plan review and implementation without an additional approval round. This supersedes a procedural preference to stop after writing the plan.
- Work happens on `codex/feedback-audit` in the current checkout so existing user edits remain present and untouched. Branch creation was approved by the tool permission review. No worktree or dependency installation is necessary.
- The connected design command initially lacked network access; one authorized retry is preparing candidates. Existing controls remain canonical. If unavailable, retain canonical controls and document that limitation rather than block functional delivery.
- The default uv cache is outside permitted writes. Use existing `.venv/bin` executables without changing dependencies.
- Independent pre-implementation review and task verification results will be recorded below.
- Independent plan review found two required corrections, accepted before implementation: provide the free-text workspace preference destination and recheck job lease expiry during publication. Add a regression for an expired lease not yet reclaimed. Trigger migrations require `sqlite3.complete_statement` parsing rather than splitting on every semicolon.


## Completion record

Implemented locally on `codex/feedback-audit`. Independent plan review and fresh
implementation review are recorded in `docs/review/2026-11-08-feedback-audit-review.md`.
All five material implementation-review findings were corrected with regressions.

Final focused audit/job/lifecycle verification: 52 passing tests. Full frontend suite at
integration: 155 files / 761 passing tests; subsequent focused audit, preference and owner
controls checks: 15 passing tests. Production build includes passing TypeScript checking.
Repository-wide lint has 60 existing issues in unrelated files; changed backend code and
audit tests are clean. Initial full backend run passed 1,409 tests, skipped two, and encountered
20 local-socket environment errors; the affected HTTP test files passed all 31 checks with
local socket access. No owner-history audit or paid semantic evaluation was run.

Ruling: use explicit unreviewed gap units for individual exchanges beyond the input bound,
while continuing other threads; use adaptive text-sized batches for ordinary long turns.
Ruling: preserve extraction versions in stored occurrences. Routine upgrades do not relabel
history or reset coverage. Fresh source signatures cover known-feedback dependencies across
threads within one workspace. A controlled stale publication does not imply uncertain billing.
Ruling: a released pre-dispatch hold must be replaced and readmitted before a new dispatch;
a live existing hold/link is reused idempotently. Unknown dispatched outcomes stay blocked.
Ruling: no commits or deployment were performed; unrelated user edits remain present.
