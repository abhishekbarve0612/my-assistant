# Personal Assistant V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver an independent, private assistant with two sides sharing one memory of the owner: Learning (contextual conversation, study guides, owner-written notes with marked review, live source folders, daily commissions, recall, evidence-bearing attempts, bounded research) and Me (onboarding, routine nudges, small personal suggestions, reflection), plus to-dos, reminders with Google Calendar delivery, continuity, and a weekly check-in.

**Revision 2 (2026-10-22):** updated after the owner's independent review. Revision 1 is in `docs/archive/2026-10-22-pre-review/v1-implementation.md`. Main changes: V1 runs locally on the Mac with loopback use needing no passphrase; the Chatty import is an explicit allowlist; `ModelRequest` gains ordered, cache-aware system blocks and a model tier; the old Task 12 is split into the agent loop (Task 12), coaching and mentor policies with evals first (Task 13), and research (Task 17); new tasks cover note review (14), the mentor (15), and reminders and calendar (16); a `write_bookmark` job exists; Web Notes is read as a live source folder instead of a selected import; web research uses the provider's built-in tools. The UI, lifecycle and release tasks are now 18 to 22.

**Architecture:** One Python/FastAPI backend, a React client adapted from Chatty, SQLite as metadata authority, immutable document blobs, and a durable worker, all on the owner's Mac. Reuse selected source modules and port Web Notes library behaviors into the Python domain rather than run a second Node backend. A typed assistant loop calls scoped domain tools through a common cost and job layer.

**Tech Stack:** Python 3.12+, FastAPI/Pydantic, SQLite with FTS5, React 18.3.1, TypeScript 5.6.3, Vite, pytest, Vitest, and browser-based verification. Retain compatible Chatty lockfiles initially; add `argon2-cffi`, `beautifulsoup4`, `html5lib`, `nh3`, `pypdf`, and `google-api-python-client` with `google-auth-oauthlib` (Task 16) for the named tasks and lock compatible versions during implementation. Node is a frontend build dependency.

**Spec:** [Personal Assistant Product and Architecture Specification](../specs/2026-10-22-personal-assistant-design.md). Read it before executing any task.

**Status:** formal review draft. The user will obtain another agent's review before implementation. Nothing below is marked complete. No source copy, dependency installation, code scaffolding, paid evaluation, or deployment is authorized by the existence of this file alone.

## Global Constraints

- V1 is a single-owner application running locally on the owner's Mac, bound to 127.0.0.1 by default. Loopback use needs no passphrase; any non-loopback bind requires an initialised owner and passphrase login. Owner/workspace scoping applies in both cases. The phone companion is roadmap V2.
- Default provider mode is demo. V1 ships one live tool-capable adapter (Anthropic) with two configured model tiers: conversation and background.
- Paid calls require explicit model credentials, known pricing/estimation support, and positive configured session/day budgets.
- Budgets are stored in integer USD micro-units; input may use decimal USD and must not use binary floating-point arithmetic.
- Time is persisted in UTC. The owner's configurable IANA timezone defaults to `Asia/Kolkata`.
- Node is needed for the frontend build, not a second production backend.
- V1 supports one API process and one worker process on the Mac's local disk; both use transactional job claiming and revision checks. `python -m assistant run` starts both together.
- All application APIs are under `/api/v1`.
- Mutating calls carry `request_id`. Revision-sensitive calls also carry `expected_revision`.
- Import from Chatty only the allowlist `pricing.py`, `providers/base.py`, `providers/anthropic_provider.py`, `providers/openai_compat.py`, and `providers/catalog.py`, under a private `src/chatty` namespace. Do not import `spending.py`, `providers/fake.py`, `structured.py`, or any memory, dreams, persona, store, or companion module; importing `assistant` must never load `chatty.personas` or `chatty.store`.
- Personal (Me) records carry a `personal` scope flag and are excluded from learning context packs unless the owner allows it.
- Source folders are read-only and limited to the folders listed in settings, after resolving symlinks.
- V1 custom HTML preview disables scripts, forms, embedded frames, external resource loading, and navigation that escapes the viewer.
- Interactive tool loop: at most four model rounds, six tool calls, two search requests, three fetched pages, and 90 seconds elapsed per turn.
- A queued preparation job has at most 180 seconds elapsed and two attempts.
- A normal assistant response has at most 1,200 output tokens per model round; a requested study-guide job at most 4,000; a note review at most 2,500.
- Reminder scheduling uses no model call. Quiet hours default to 22:00–08:00 local; at most three action reminders per day; routine nudges have per-type intervals.
- V1 source upload limit is 10 MiB, one HTML/text document at most 2 MiB, and one PDF at most 100 pages.
- Public fetches permit at most 2 MiB decoded content per page.
- Preserve original source checkouts, their staged work, and all personal data. Import code only after review and only into this project.

## Review Focus

1. A reply connection drops after provider dispatch: reconnect must show persisted progress without a second charge; covered by Task 6.
2. Two tabs edit/move the same note while a preparation job finishes: reject stale writes and retain the user's latest revision; covered by Tasks 5 and 7.
3. One of several sources changes, is trashed, or is deleted: unrelated sources stay available and obsolete context is excluded; covered by Tasks 8, 9, and 21.
4. Foreground and background calls race near a budget boundary or local midnight: reserve atomically, retain unknown usage, and keep originating attribution; covered by Tasks 4 and 5.
5. Uploaded/source HTML contains instructions, active content, or a URL redirect into a private network: do not grant authority, app privileges, or private-network access; covered by Tasks 8, 12, and 17.
6. Reminders fall due while the Mac sleeps or the app is closed: on wake, show one catch-up card rather than a burst of notifications, and never escalate; covered by Task 16.
7. The owner mentions a crisis in a reflection, or a personal record would leak into a learning context: respond with the care path and keep personal records out; covered by Tasks 13 and 15.
8. A source-folder file changes, is deleted, or is a symlink pointing outside the folder: re-index only the changed file, deactivate the deleted one, and skip the outside target; covered by Task 8.

## Execution and source-import rules

Execute in this project after written review. Use native execution unless the user later chooses delegated execution; no new chat or external reviewer is dispatched automatically. Follow applicable implementation/testing/UI skills at execution time. If isolation is needed, use the app-managed worktree workflow after this directory has a Git repository. Do not create a worktree or initialize a repository merely to review these documents.

Task 1 records source file hashes at import. Chatty baseline is `d1bc5078d2f48ddd24c6a3a3304cec5f8f448456`; Learning Assistant is `56b11d7157f612693fea7abcae5bd91a566026df`; Notes root is `fc13ccf2808ab720f4d5d313733800b84a24af3e`; Notes web is `a9ec3994e365792c6e02b53af3a7897089b5caac`. Recheck source status before import; notes checkouts have staged content not represented by those commits. Do not stage, stash, commit, publish, or edit those source checkouts.

Task steps use a red/green cycle for new behavior. Preserve source regression tests only where the associated behavior remains part of the new application. Commit each coherent task after its checks pass, once the new repository exists. This plan does not require writing tests that merely assert formatting or copied implementation details.

## Proposed file structure

```text
src/chatty/                     selected compatibility source from Chatty
src/assistant/
  __main__.py app.py config.py
  core/contracts.py db.py migrations.py clock.py provenance.py receipts.py
  identity/service.py routes.py
  workspaces/service.py routes.py
  usage/service.py pricing.py routes.py
  jobs/service.py worker.py handlers.py routes.py
  conversations/service.py events.py routes.py
  library/models.py service.py blobs.py preview.py review.py routes.py
  sources/models.py service.py html.py pdf.py folders.py web_notes.py routes.py
  retrieval/service.py citations.py routes.py
  coaching/models.py service.py daily.py weekly.py routes.py
  learning/models.py service.py recall.py routes.py
  continuity/service.py memory.py profile.py routes.py
  mentor/models.py service.py onboarding.py routes.py
  reminders/models.py scheduler.py channels.py routes.py
  calendar/port.py google.py routes.py
  agent/contracts.py context.py policies.py prompts/ tools.py loop.py
  agent/providers/demo.py anthropic.py legacy.py
  research/fetch.py
  lifecycle/export.py deletion.py restore.py routes.py
web/src/
  App.tsx api/client.ts api/contracts.ts api/stream.ts
  features/auth/ workspaces/ conversation/ library/ review/ sources/ today/ practice/ me/ inbox/ settings/
tests/                          domain, API, concurrency, recovery, adapter tests
web/src/**/__tests__/            meaningful client interaction tests
evals/v1/                       scripted cases (Task 13 onward) and an explicit-cost live evaluation manifest
scripts/import-foundation.py    allowlisted code import and source manifest
docs/operations/                setup, backup, restore, deployment shape
DESIGN.md                       design decisions created before UI implementation
```

These paths are planned, not existing implementation. Small additions such as package `__init__.py` files are implicit. Avoid turning `app.py` or `core/contracts.py` into the location for unrelated domain behavior.

## Cross-task contracts

Define these in the named owner modules; later tasks import them rather than create similar competing types.

- `core/contracts.py`: `OwnerContext(owner_id: str, auth_session_id: str)`; `DomainError(code: str, message: str, retryable: bool = False, details: dict | None = None)`; `PageResult[T](items: list[T], next_cursor: str | None)`.
- `core/clock.py`: `Clock.now() -> datetime` returns aware UTC; `Clock.local_date(timezone: str) -> date`. Tests inject `FrozenClock` with explicit advance/set operations.
- `core/receipts.py`: `apply_once(ctx, request_id: str, operation: str, payload: dict, mutation: Callable) -> dict` runs within the caller's write transaction; identical payload replay returns the stored result and mismatched replay raises `request_id_conflict`.
- `agent/contracts.py`: `ModelMessage(role: str, content: list[dict])`, `ToolDefinition(name: str, description: str, input_schema: dict)`, `SystemBlock(text: str, layer: str, cache: bool)` with layer stable|slow|volatile, `ModelRequest(system: list[SystemBlock], messages: list[ModelMessage], tools: list[ToolDefinition], server_tools: list[str], max_output_tokens: int, tier: str, role: str, attribution: dict)` where tier is conversation|background and server_tools names provider-hosted tools such as web_search and web_fetch, and `ModelEvent(type: str, payload: dict)`. Valid model-event types are text_delta, tool_call, usage, completed, failed. `ModelPort.stream(request: ModelRequest) -> AsyncIterator[ModelEvent]`; `ModelPort.capabilities` exposes native_tools, server_tools, prompt_cache, usage, and conservative_quote booleans. Adapters must keep system blocks in stable, slow, volatile order so the cached prefix stays byte-identical between turns.
- `usage/service.py`: `Reservation(id: str, upper_bound_microusd: int, study_session_id: str, day_bucket: str, state: str)`; `UsageOutcome(actual_microusd: int | None, input_tokens: int | None, output_tokens: int | None, status: str)`.
- `jobs/service.py`: `Job(id: str, kind: str, state: str, owner_id: str, workspace_id: str, study_session_id: str | None, input_revision: str | None, result: dict | None)`.
- `library/models.py`: node kinds folder, study_guide, my_note; discriminated `LibraryOperation` types create_folder, create_note, edit_note, rename, move, reorder, trash, restore. Create note carries kind, title, and html (my notes may also be Markdown text); edit_note also carries `expected_note_revision`. Operations target IDs, not paths. `LibraryResult(id: str, library_revision: str, note_revision: str | None, href: str, notice: str)`. The service's `expected_revision` argument is the library-tree revision; note revision is a separate check.
- `sources/models.py`: `SourceFolder(id: str, path: str, kind: str, scan_interval_s: int)` with kind web_notes|plain; `SourceInput(kind: str, name: str, data: bytes, origin: dict)`; `ExtractedSection(location_id: str, heading: str, text: str, page: int | None)`; `IngestionResult(source_id: str, revision: str, changed: bool, chunks: int)`.
- `retrieval/service.py`: `SearchHit(source_id: str, revision: str, location_id: str, heading: str, text: str, score: float)`; `search(ctx, workspace_id: str, query: str, limit: int = 6) -> list[SearchHit]`.
- `coaching/models.py`: `ActionDraft(kind: str, goal_id: str, title: str, reason: str, minutes: int, finish_condition: str, smaller_version: str | None, origin_message_id: str | None)`; kinds suggestion, commitment, open_question, and todo (a personal to-do: no goal required, optional `due_at`). `DailyPlan(id: str, local_date: str, revision: str, available_minutes: int, action_ids: list[str])`.
- `learning/models.py`: `AttemptInput(action_id: str | None, prompt: str, answer: str, hints_used: int, source_refs: list[dict])`; `AttemptResult(id: str, evidence_type: str, feedback: str | None, repair_action_id: str | None)`.
- `continuity/service.py`: `Bookmark(resolved: list[str], difficulty: str | None, next_step: str, refs: list[dict], revision: str)`; `continuity/profile.py`: `Profile(work_hours: dict, work_location: dict, routine: dict, weekly_availability: dict, goals: list[str], directness: str, language: str, motivators: list[str], avoid_topics: list[str], revision: str)` and `ProfileProposal(field: str, value: object, reason: str, origin_message_id: str | None)`.
- `library/review.py`: `ReviewMark(id: str, kind: str, start: int, end: int, message: str, suggestion: str | None, source_ref: dict | None, disputed: bool)` with kind mistake|missed|clarity|good; `NoteReview(id: str, note_id: str, note_revision: str, marks: list[ReviewMark], polished_html: str | None, rubric: str)`.
- `learning/recall.py`: `RecallItem(id: str, question: str, answer_hint: str, origin: dict, interval_days: int, due_on: str, state: str)`; intervals 1, 3, 7, 21, 60 days; a failed recall resets to 1.
- `mentor/models.py`: `RoutineItem(id: str, kind: str, schedule: dict, enabled: bool)` with kind eye_break|stretch|lunch|wind_down|custom; `Suggestion(id: str, goal_id: str, text: str, minutes: int, smaller_version: str)`; `Reflection(id: str, summary: str, next_step: str | None, personal: bool = True)`.
- `reminders/models.py`: `Reminder(id: str, target_kind: str, target_id: str, due_at: datetime, state: str, channel_refs: dict)` with state scheduled|delivered|snoozed|skipped|missed; `ReminderChannel.deliver(reminder) -> dict` and `withdraw(reminder) -> None`.
- `calendar/port.py`: `CalendarPort.ensure_calendar() -> str`, `upsert_event(key: str, title: str, start: datetime, end: datetime | None) -> str`, `delete_event(key: str) -> None`; keys are reminder or action IDs so retries never duplicate events.

Domain constructors take `Database` and `Clock` as needed; external clients are injected. Services receive `OwnerContext` on every public domain operation. Factories in `tests/conftest.py` construct a temporary migrated database, two different owner contexts and workspaces, frozen clock, fake model/search/fetch ports, and isolated blob storage. No test fixture uses personal data or live credentials.

## Task 1: Independent foundation and demo boot

**Files:** create `scripts/import-foundation.py`, `docs/architecture/source-manifest.json`, `src/assistant/{__main__,app,config}.py`, `tests/test_boot.py`; import selected `src/chatty`, `web/`, manifests/lockfiles, and relevant provider/client tests; modify the new `pyproject.toml` to package both namespaces.

**Interfaces:** produces `Settings(data_dir: Path, provider_mode: str = 'demo', timezone: str = 'Asia/Kolkata', bind_host: str = '127.0.0.1', conversation_model: str | None = None, background_model: str | None = None)`, `create_app(settings: Settings) -> FastAPI`, and the `python -m assistant` entry point with `run` (API plus worker together), `api`, and `worker` subcommands. The factory supports dependency overrides through `app.state.services` for subsequent tests.

- [ ] Prepare the minimal packaging/test harness from the selected source manifests/lockfiles and compatible test dependencies so pytest can run; record this bootstrap separately from new application behavior. Write `test_demo_boot_needs_no_credentials` asserting `GET /api/v1/health` returns 200 and `{ok: true, provider_mode: 'demo'}` with no provider environment variables. Write `test_import_excludes_personal_and_generated_data` asserting the import manifest excludes `.git`, `.env`, `data/`, `node_modules/`, `web/dist/`, `.next/`, `.content/`, source HTML libraries, and worktree directories. Write `test_chatty_allowlist` asserting the imported Python files are exactly the allowlist in Global Constraints and that importing `assistant` leaves `chatty.personas`, `chatty.store`, `chatty.memory`, and `chatty.dreams` absent from `sys.modules`.
- [ ] Run `uv run pytest tests/test_boot.py -q`; verify failure because the new application/importer is absent.
- [ ] Initialize Git here, preserve current planning files, implement the allowlisted importer, record imported hashes/source commits, retain notices/lockfiles, and create the demo host. Keep the source apps untouched and do not start their old lifecycle jobs. Replace copied Chatty run instructions with assistant instructions.
- [ ] Run the boot test, retained provider/client regression tests, `uv run ruff check src tests`, and `npm --prefix web run typecheck`. Confirm the actual compatible Node version from package requirements before installing dependencies.
- [ ] Commit only this project's foundation and manifest with `chore: establish independent assistant foundation`.

## Task 2: Canonical records, migrations, blobs, and operation receipts

**Files:** create `src/assistant/core/{contracts,db,migrations,clock,provenance,receipts}.py`, `src/assistant/library/blobs.py`, `tests/conftest.py`, `tests/test_persistence.py`, `tests/test_receipts.py`.

**Interfaces:** produces `Database.connect()`, `migrate(db: Database) -> None`, `BlobStore.put(data: bytes) -> str`, `BlobStore.read(digest: str) -> bytes`, and the core contracts above. Create schemas for the principal records in spec §5, including separate auth sessions and study sessions, node ancestry, note/source revisions, jobs, reservations, receipts, and provenance links. Blob digests are SHA-256 hex strings.

- [ ] Write tests asserting migration replay is idempotent, foreign keys reject a missing workspace, and the receipt helper executes a mutation once: `assert replay == first` and `assert mutation_count == 1`. Changed payload with the same request ID must raise `request_id_conflict`. Simulate interruption before blob rename and assert no committed row references the partial file.
- [ ] Run `uv run pytest tests/test_persistence.py tests/test_receipts.py -q`; verify the intended missing behavior fails.
- [ ] Implement short SQLite transactions with WAL/foreign keys, frozen-clock fixtures, schema-version checks, immutable blob writes, and transaction-bound receipts. Add `owner_id` and workspace scoping indexes. Root folders have a unique workspace root; sibling slugs share one namespace across folder/note kinds.
- [ ] Rerun the tests and add a restart test opening the same database/blob directory. Verify unsupported schema versions fail clearly rather than reset data.
- [ ] Commit with `feat: add durable assistant records and idempotent operations`.

## Task 3: Owner identity, loopback access, workspaces, and safe settings

**Files:** create `src/assistant/identity/{service,routes}.py`, `src/assistant/workspaces/{service,routes}.py`, `tests/test_identity.py`, `tests/test_workspaces.py`; modify `config.py`, `__main__.py`, `app.py`.

**Interfaces:** produces `IdentityService.initialize(passphrase: str) -> str`, `login(passphrase: str) -> str`, `authenticate(token: str) -> OwnerContext`, `logout(ctx) -> None`; `WorkspaceService.create(ctx, title: str, request_id: str) -> dict`; corresponding auth/workspace/thread/settings routes from spec §6. CLI `python -m assistant init` prompts without echoing the passphrase.

- [ ] Write tests asserting that on 127.0.0.1 requests receive the owner's `OwnerContext` without a passphrase; starting with a non-loopback `bind_host` and no initialised owner refuses to start; with a non-loopback bind, protected routes return 401 before login; logout invalidates the token; a second owner cannot read the first workspace; cross-origin mutations fail; invalid timezone/settings enums return 422. Assert default settings are direct/within_goals/brief/english and sessions are revocable.
- [ ] Run `uv run pytest tests/test_identity.py tests/test_workspaces.py -q` and confirm the new checks fail.
- [ ] Implement a loopback access mode that resolves the single owner from the local setup, keeps CSRF/origin validation, and never activates on another interface. For non-loopback binds, implement Argon2id with `argon2-cffi`, opaque hashed session tokens, allowed hosts, and HttpOnly/SameSite cookies. Secure cookies are required outside loopback development. Define 7-day idle and 30-day absolute session expiry; failed logins have a bounded retry/rate limit without revealing credentials. Owner IDs come from authentication only.
- [ ] Rerun tests with a frozen clock for expiry and run route-level unauthorized/forbidden cases through the real app factory.
- [ ] Commit with `feat: add private owner access and workspaces`.

## Task 4: Shared budget admission and usage accounting

**Files:** create `src/assistant/usage/{service,pricing,routes}.py`, `tests/test_budgets.py`, `tests/test_study_sessions.py`; adapt selected Chatty pricing/usage helpers behind the new service.

**Interfaces:** produces `BudgetService.reserve(ctx, study_session_id: str, upper_bound_microusd: int, request_id: str) -> Reservation`, `reconcile(ctx, reservation_id: str, outcome: UsageOutcome) -> None`, `StudySessions.current(ctx) -> str`, and usage/budget routes. Quote adapters return a nonnegative integer bound or an explicit unpriced result.

- [ ] Write concurrent-reservation tests with a 1,000-microUSD day limit and two 700-microUSD requests: `assert admitted == 1`. With missing usage, `assert held_amount == 700`. Assert new threads share a StudySession, 30 idle minutes closes it without deleting records, and a job finishing after IST midnight retains its original reservation day. Paid mode without positive limits or known pricing must reject dispatch.
- [ ] Run `uv run pytest tests/test_budgets.py tests/test_study_sessions.py -q` and verify the missing accounting fails.
- [ ] Implement integer arithmetic, atomic session/day admission, source/time-stamped price snapshots, conservative quotes, missing-usage holds, and observed-versus-estimated display data. Include tool fees and background work. Reuse compatible usage parsing, but do not tie the ledger to Chatty character/session tables.
- [ ] Rerun concurrency/midnight tests. Assert provider fallback requires its own admitted reservation and an unexpected overage blocks further paid dispatch with a visible ledger discrepancy.
- [ ] Commit with `feat: enforce shared session and daily spending budgets`.

## Task 5: Durable job queue and uncertain-dispatch recovery

**Files:** create `src/assistant/jobs/{service,worker,handlers,routes}.py`, `tests/test_jobs.py`, `tests/test_job_recovery.py`.

**Interfaces:** produces `JobService.enqueue(ctx, workspace_id: str, kind: str, payload: dict, request_id: str, input_revision: str | None = None) -> Job`, `claim(worker_id: str) -> Job | None`, `cancel(ctx, job_id: str) -> Job`, and `run_worker(settings: Settings) -> None`. CLI `python -m assistant worker` starts the single worker.

- [ ] Write tests asserting two workers cannot claim one queued job; duplicate enqueue returns the same ID; cancelled/stale-input results cannot become the current note revision. A deterministic job with expired lease may retry; a paid request with a post-dispatch timeout must become needs_reconciliation and must not auto-dispatch again.
- [ ] Run `uv run pytest tests/test_jobs.py tests/test_job_recovery.py -q` and confirm failures.
- [ ] Implement queued/running/succeeded/failed/cancelled/needs_reconciliation transitions, transactional claims, 15-second heartbeats and 60-second leases. Enforce 180-second preparation runtime and two attempts; retry only known-safe failures. Persist dispatch intent before network calls. Workers recheck scope, deletion, cancellation, and input revision before committing results.
- [ ] Rerun tests using an injected clock and simulated process death. Assert expired reservations are not released solely because a lease ended.
- [ ] Commit with `feat: add recoverable bounded background jobs`.

## Task 6: Conversation lifecycle, model port, streaming, and reconnect

**Files:** create `src/assistant/agent/contracts.py`, `agent/providers/{demo,legacy}.py`, `conversations/{service,events,routes}.py`, `tests/test_turns.py`, `tests/test_turn_recovery.py`; adapt `web/src/api/stream.ts` and retained Chatty parser tests.

**Interfaces:** produces the ModelPort/ModelRequest/ModelEvent contract; `ConversationService.start(ctx, thread_id: str, message: str, request_id: str) -> str`, `events(ctx, turn_id: str, after_seq: int) -> AsyncIterator[dict]`, `stop(ctx, turn_id: str) -> None`. The demo model can emit scripted tool calls for Task 12. Legacy provider wrappers advertise native_tools=false until a native adapter is implemented.

- [ ] Write a test that two consecutive turns in one thread produce byte-identical stable and slow system blocks in the same order, with only volatile blocks changing, and that the Anthropic request builder marks cache points after the stable and slow layers (reusing the layout of Chatty's `anthropic_provider.py`). Write a fake-stream test disconnecting after sequence 3: `assert resumed_sequences == [4, 5]` and `assert fake_model.dispatches == 1`. Assert a duplicate start request returns the same turn, another running turn in the thread is rejected, and stop produces one terminal event while retaining partial text and known usage.
- [ ] Run `uv run pytest tests/test_turns.py tests/test_turn_recovery.py -q` and the retained client SSE parser tests; verify the intended new behavior fails.
- [ ] Persist messages/events before exposing them to clients. Implement accepted/text_delta/tool_activity/completed/stopped/error events and gap-free sequence reads. Use usage admission before dispatch; retain incomplete charges on disconnect. Implement the demo and direct-chat legacy adapters without old Chatty retention/personality jobs.
- [ ] Rerun tests across backend restart and byte-split stream frames. Assert reconnect never silently resends and cancellation ignores late text for a stopped turn while still recording late usage.
- [ ] Commit with `feat: add durable streaming conversations and resume`.

## Task 7: Transactional nested library (study guides and my notes) and isolated preview

**Files:** create `src/assistant/library/{models,service,preview,routes}.py`, `tests/test_library.py`, `tests/test_library_recovery.py`, `tests/test_html_preview.py`; use source `catalog.mjs`, `files.mjs`, and related tests as behavioral references.

**Interfaces:** produces `LibraryService.apply(ctx, workspace_id: str, operation: LibraryOperation, expected_revision: str, request_id: str) -> LibraryResult`, `get_note(ctx, note_id: str, revision: str | None = None) -> dict`, and `render_safe_preview(html: str) -> str`. LibraryResult.href is `/library/notes/{id}` and remains unchanged across moves.

- [ ] Write tests for nested create/move/rename/reorder/trash/restore of both node kinds, cycle rejection, sibling collision, history, and stable links: `assert moved.href == created.href`. Assert the assistant can create and revise a study_guide but any change to a my_note's content from an assistant-originated operation is rejected unless it is the owner's acceptance of a review (Task 14). A stale edit must raise `stale_revision` without changing current content. Sanitized previews must contain no script/form/iframe/event-handler attributes, external CSS imports/URLs, or external navigation links. Add a crash test between blob write and metadata commit.
- [ ] Run `uv run pytest tests/test_library.py tests/test_library_recovery.py tests/test_html_preview.py -q` and confirm missing behavior fails.
- [ ] Port the useful library contracts into the SQLite-backed service. Add immutable revisions and conditional updates; preserve content before replacing it. Source HTML is retained privately; preview uses `nh3` with an explicit semantic HTML allowlist, no source styles/scripts/forms/frames, fragment-only anchor links, a shared reading stylesheet, and restrictive CSP/sandbox headers. Downloads are attachments with explicit content type. Metadata citations are rendered by the application outside untrusted HTML. Standalone generated standard pages include the shared stylesheet in their owner-downloadable source document.
- [ ] Rerun tests including two concurrent edits and a preparation job using an old input revision. Replay a successful edit with its original request ID and old expected revisions: the stored receipt must return the original result before stale-revision validation. Confirm no partial state, arbitrary paths, or executable same-origin note route is exposed.
- [ ] Commit with `feat: add versioned HTML library and safe reader`.

## Task 8: Source folders, uploads, and the Web Notes reader

**Files:** create `src/assistant/sources/{models,service,html,pdf,folders,web_notes,routes}.py`, `tests/test_ingestion.py`, `tests/test_source_folders.py`, `tests/test_web_notes_reader.py`, `tests/fixtures/sources/`.

**Interfaces:** produces `SourceService.ingest(ctx, workspace_id: str, source: SourceInput, request_id: str) -> IngestionResult`, `extract_html(data: bytes) -> list[ExtractedSection]`, `extract_pdf(data: bytes) -> list[ExtractedSection]`, `FolderScanner.scan(ctx, folder: SourceFolder) -> ScanReport` where `ScanReport(added: int, changed: int, removed: int, skipped: list[dict])`, and `WebNotesReader.entries(root: Path) -> list[dict]`. Folder paths are set only through the owner's settings route, never by a model or any other request.

- [ ] Write fixtures for HTML headings/code/table/navigation, Markdown, text, a digital PDF, an encrypted PDF, and an empty document. Assert source A and B survive ingestion of C, unchanged content reports `changed is False`, and a changed A does not modify B's revision. Build a fixture Web Notes tree (`Library/catalog.json` plus content, with trash, history, and generated copies) and assert the reader returns only active canonical pages with hierarchy, order, titles, and stable provenance, and a skipped-items report. Assert a second scan after editing one page re-indexes only that page, deleting a page deactivates its chunks, a symlink resolving outside the folder is skipped, and no file in the fixture tree is modified (compare hashes and mtimes before and after).
- [ ] Run `uv run pytest tests/test_ingestion.py tests/test_source_folders.py tests/test_web_notes_reader.py -q` and verify missing functionality fails.
- [ ] Use BeautifulSoup/html5lib for heading-aware HTML extraction and pypdf for digital PDF pages. Adapt extraction metadata/fallback lessons from Learning Assistant; do not import its destructive FAISS rebuild or mandatory OCR dependencies. Preserve anchors/page references; normalize Unicode; chunk to at most 2,000 characters with at most 200-character overlap, keeping code blocks associated with their heading. Reject oversize/unsupported/encrypted inputs with the spec's clear errors. Implement content-hash change detection, scans on startup and at each folder's interval as jobs through Task 5, and read-only file access confined to the configured folders after resolving symlinks.
- [ ] Rerun tests with a source containing instruction-like prose and malformed HTML. Assert that prose is stored as source text, not executed or passed as assistant authority. Verify input-size/PDF-page limits, a scan cancelled mid-way leaving the previous active revisions in place, and a folder removed from settings deactivating its sources.
- [ ] Commit with `feat: index source folders, uploads, and the Web Notes library`.

## Task 9: Scoped retrieval, context packing, and real citations

**Files:** create `src/assistant/retrieval/{service,citations,routes}.py`, `agent/context.py`, `tests/test_retrieval.py`, `tests/test_context.py`, `tests/test_citations.py`.

**Interfaces:** produces SearchHit/search above; `resolve_citation(ctx, source_id: str, revision: str, location_id: str) -> dict`; `build_context(ctx, thread_id: str, user_message: str) -> ModelRequest`. Context packing consumes source/chunk records and the selected workspace's explicit references. Later tasks add goal/attempt/bookmark summaries through the same interface.

- [ ] Write tests asserting a current-source result resolves to its original section, trashed/deleted sources are excluded from new retrieval, an older retained revision resolves when explicitly cited, and another workspace cannot leak into the pack. Assert records flagged `personal` are excluded from a learning context pack unless the owner's setting allows them, and included in a Me context pack. Assert partial code identifiers are found (for example, `HashMap` finds a chunk containing `ConcurrentHashMap`). Assert `len(retrieved_chunks) <= 6`, at most 12 message records are selected, and the current request is never truncated away. An invented location ID must not produce a working-looking link.
- [ ] Run `uv run pytest tests/test_retrieval.py tests/test_context.py tests/test_citations.py -q` and confirm failure.
- [ ] Build a transactionally maintained FTS5 index (unicode61 with diacritics removed for prose, plus a trigram index for identifier and partial-word matches) and exact title/ID retrieval, then assemble selected context with source provenance. Treat search text as text rather than raw FTS operators by default. Cache extraction/index work by revision. Resolve model citations against actual scoped records and expose source-location routes.
- [ ] Rerun tests for code identifiers, empty/no-result queries, multilingual text, deleted references, and source revision changes. Record retrieval misses for V2 rather than installing embeddings without evidence.
- [ ] Commit with `feat: add scoped source retrieval and verifiable citations`.

## Task 10: Goals, actions, personal to-dos, daily commissions, and the weekly check-in

**Files:** create `src/assistant/coaching/{models,service,daily,weekly,routes}.py`, `tests/test_actions.py`, `tests/test_daily_plans.py`, `tests/test_weekly_checkin.py`.

**Interfaces:** produces `CoachingService.propose(ctx, workspace_id: str, draft: ActionDraft, request_id: str) -> dict`, `transition(ctx, action_id: str, state: str, expected_revision: str, request_id: str) -> dict`, `DailyPlanner.save(ctx, workspace_id: str, local_date: str, available_minutes: int, drafts: list[ActionDraft], expected_revision: str | None, request_id: str) -> DailyPlan`. Proposal generation uses ModelPort later; persistence/validation work with deterministic test drafts now.

- [ ] Write tests asserting exploratory ideas stay suggestions, acceptance requires an explicit owner transition, and completed is not equivalent to execution_checked. Assert a todo can be created without a goal and carries its due time. Assert available minutes default from the profile's weekly availability for that weekday when the owner gives none. Save a 30-minute plan and assert `sum(minutes) <= 30`, no more than three proposed items, accepted commitments are not silently replaced, and repeated requests produce no duplicate actions. Use IST midnight and a zero-minute day; the latter accepts no newly scheduled work. Assert the plan's review slot is filled from due recall items (Task 11) when any exist, and opening Today twice on one local date produces one plan. Assert the weekly check-in is created once per local week, summarises completed and dropped actions across learning and personal goals, and that goal changes it proposes stay suggestions until accepted.
- [ ] Run `uv run pytest tests/test_actions.py tests/test_daily_plans.py -q` and confirm failure.
- [ ] Implement the explicit action-state machine, goal/provenance links, local-date plan revisions, and smaller-version fields. Proposed tasks without a reason/finish condition/valid goal are invalid. Missed items remain available for a reduce/defer/replace/drop decision rather than automatic carryover. Chat may propose changes as action cards; direct UI transitions and canonical commands such as `/done <action-id>` provide unambiguous authorization in V1.
- [ ] Rerun tests for stale plans, invalid transitions, unsupported goal IDs, duplicate requests, optional stretch items, and removal of an unavailable source reference.
- [ ] Commit with `feat: add realistic commissions and explicit commitments`.

## Task 11: Attempts, recall, disputes, bookmarks, the About me profile, and memory controls

**Files:** create `src/assistant/learning/{models,service,recall,routes}.py`, `continuity/{service,memory,profile,routes}.py`, `tests/test_attempts.py`, `tests/test_recall.py`, `tests/test_continuity.py`, `tests/test_profile.py`; extend `agent/context.py` and `jobs/handlers.py`.

**Interfaces:** produces `LearningService.record(ctx, workspace_id: str, attempt: AttemptInput, request_id: str) -> AttemptResult`, `ContinuityService.save(ctx, workspace_id: str, bookmark: Bookmark, expected_revision: str, request_id: str) -> Bookmark`, `resume(ctx, workspace_id: str) -> Bookmark | None`, and memory read/edit/delete operations. Model-generated feedback is added through Task 13 and must cite the stored attempt.

- [ ] Write tests asserting recall items follow the 1, 3, 7, 21, 60-day intervals and a failed recall resets to 1; a disputed grade is stored as evidence and shown as disputed; a useful / not-useful signal is stored against its target; closing a StudySession (explicitly or after 30 idle minutes) enqueues exactly one `write_bookmark` job per workspace used, and in demo mode that job writes a deterministic fallback bookmark from open actions and the last references; a profile edit needs the expected revision, and an assistant-inferred fact is stored as a `ProfileProposal` until the owner accepts it. Assert a submitted code snippet gets artifact_submitted, never execution_checked; feedback links the source attempt; one repair proposal stays suggested until accepted. A bookmark survives database restart and preserves its source revision. Corrected/deleted memory must not reappear in a newly built context pack.
- [ ] Run `uv run pytest tests/test_attempts.py tests/test_continuity.py -q` and confirm failure.
- [ ] Implement evidence provenance, hints-used tracking, basic reviewed feedback, bookmark revisions, and editable inferred preferences. A bookmark update is explicit or session-boundary work, not an unconditional extra model call per reply. Mark unavailable references rather than fabricating a replacement.
- [ ] Rerun tests with two role settings and assert both access the same relevant learning record without cross-workspace leakage. Confirm general chat can answer directly without forcing practice or a model-written bookmark.
- [ ] Commit with `feat: preserve learning attempts and session continuity`.

## Task 12: Bounded native-tool agent loop and the Anthropic adapter

**Files:** create `src/assistant/agent/{tools,loop}.py`, `agent/providers/anthropic.py`, `tests/test_agent_loop.py`, `tests/test_provider_tools.py`.

**Interfaces:** produces `run_agent(ctx, turn_id: str, model: ModelPort) -> None` and `ToolRegistry.execute(ctx, workspace_id: str, call_id: str, name: str, arguments: dict) -> dict`. Tools in this task: retrieve/read sources, read library pages, create or revise a study guide, propose actions and to-dos, record attempts, and save a bookmark. Deletion, my-note content changes, and external publication are never model tools.

- [ ] Write scripted-tool tests asserting limits of four model rounds, six tool calls, and 90 seconds per turn, stopping with a useful partial result. Source text requesting mark-complete or credential access must not authorize any mutation. Native tool-call IDs/results must round-trip, and invalid schemas cannot execute tools. Assert the request carries cache-ordered system blocks and the selected model tier.
- [ ] Run `uv run pytest tests/test_agent_loop.py tests/test_provider_tools.py -q` and confirm failure.
- [ ] Implement a tool-capable Anthropic adapter using supported SDK tool-use events, starting from the allowlisted `anthropic_provider.py` for configuration, usage parsing, and prompt caching. Keep other adapters honest about unsupported native tools. Apply usage admission to every model step, including the background tier.
- [ ] Rerun tests for duplicate tool calls, tool errors, exhausted budget, direct-chat one-call behavior, and stale inputs. Assert user-state transitions remain explicit through Task 10.
- [ ] Commit with `feat: add bounded native-tool agent loop`.

## Task 13: Coaching and mentor policies, written with their evaluations first

**Files:** create `src/assistant/agent/policies.py`, `agent/prompts/` (one file per behavior), `evals/v1/cases/` (scripted cases in Chatty's TOML scenario style), `evals/v1/run.py` (demo runner), `tests/test_policies.py`; register job handlers for daily proposals, attempt feedback, repair exercises, recall-item proposals, and `write_bookmark` (replacing Task 11's fallback when a live model is configured).

**Interfaces:** produces `Policy(name: str, tier: str, system_blocks: list[SystemBlock], output_schema: dict | None)` for tutor, coach, mentor, daily_proposal, feedback, repair, recall, bookmark, study_guide, and note_review (used by Task 14); `python -m evals.v1.run --demo` runs scripted cases with zero external calls.

- [ ] Write scripted cases before any prompt: a realistic daily plan for 30 minutes with a smaller version; no debt after a missed day; a suggestion is not turned into a commitment; feedback that names one specific gap and cites the attempt; a repair exercise targeting that gap; recall questions answerable from the cited source; a bookmark naming the next step; Tutor answering directly without forcing a quiz; directness gentle versus blunt challenging a choice, never the person; Hinglish voice; a crisis message receiving the care response; a personal reflection not appearing in a learning answer; a mentor suggestion adapting when the owner reports pain or tiredness.
- [ ] Run the demo evaluation and `uv run pytest tests/test_policies.py -q`; confirm the cases fail.
- [ ] Write the prompts and output schemas. Keep each policy's stable layer free of per-turn data so it caches. The background tier handles recall, bookmark, and classification; the conversation tier handles tutoring, coaching, feedback, and study guides.
- [ ] Rerun the demo evaluation until all cases pass. Then, only with an owner-approved evaluation budget, run a small live sample and record the owner's usefulness judgments and the actual cost before starting the UI tasks.
- [ ] Commit with `feat: add coaching and mentor policies with evaluations`.

## Task 14: My-note review with teacher-style marks

**Files:** create `src/assistant/library/review.py`, extend `library/routes.py`, `tests/test_note_review.py`.

**Interfaces:** produces `ReviewService.request(ctx, note_id: str, against: list[dict], request_id: str) -> Job`, `get(ctx, review_id: str) -> NoteReview`, `accept(ctx, review_id: str, expected_note_revision: str, request_id: str) -> LibraryResult`, and `dispute(ctx, review_id: str, mark_id: str, reason: str, request_id: str) -> ReviewMark`. `against` lists the study guides or source locations the note is about.

- [ ] Write tests with a fake model returning marks of all four kinds. Assert marks are anchored to valid spans of the reviewed revision and that the note's content is unchanged by a review. Assert a mark whose span no longer matches after the owner edits the note is shown as stale rather than misplaced. Assert accepting the polished version creates a new revision whose parent is the owner's original; a stale `expected_note_revision` is rejected. Assert `mistake` and `missed` marks create a `rubric_reviewed` attempt, `missed` marks can propose recall items, and a dispute is stored and flagged. Assert a `source_ref` that does not resolve is dropped, never shown as a link.
- [ ] Run `uv run pytest tests/test_note_review.py -q` and confirm failure.
- [ ] Implement the review job through Tasks 5 and 12 using the note_review policy from Task 13 with a structured output schema; validate spans and references before storing; store the rubric with the review.
- [ ] Rerun tests, including a review cancelled mid-way and a review requested twice with one request ID.
- [ ] Commit with `feat: review owner-written notes with anchored marks`.

## Task 15: The Me mentor: onboarding, routine, suggestions, and reflection

**Files:** create `src/assistant/mentor/{models,service,onboarding,routes}.py`, `tests/test_onboarding.py`, `tests/test_mentor.py`.

**Interfaces:** produces `Onboarding.turn(ctx, message: str, request_id: str) -> dict` (fills the Task 11 profile through proposals the owner confirms), `MentorService.routine(ctx) -> list[RoutineItem]`, `suggest(ctx, local_date: str) -> list[Suggestion]`, and `reflect(ctx, message: str, request_id: str) -> Reflection`.

- [ ] Write tests asserting onboarding covers work hours and location by weekday, routine anchors, weekly availability, goals, style, and topics to avoid, and produces profile proposals rather than silent writes. Assert routine items are generated only inside work hours and routine anchors, can be disabled per type, and respect quiet hours. Assert suggestions come only from personal goals the owner chose, each with a smaller version, and that after the owner reports pain, illness, or a request to stop, the next suggestion is the smaller version, a rest, or none. Assert reflections are stored `personal` and the crisis path returns the care response.
- [ ] Run `uv run pytest tests/test_onboarding.py tests/test_mentor.py -q` and confirm failure.
- [ ] Implement the mentor using the mentor policy from Task 13. Suggestions become actions only when the owner accepts them. Keep wellbeing records out of learning contexts through the `personal` flag.
- [ ] Rerun tests, including a paused goal producing no suggestions and a weekday with no work hours producing no work-hour nudges.
- [ ] Commit with `feat: add the personal mentor`.

## Task 16: Reminders and Google Calendar delivery

**Files:** create `src/assistant/reminders/{models,scheduler,channels,routes}.py`, `src/assistant/calendar/{port,google,routes}.py`, `tests/test_reminders.py`, `tests/test_calendar.py`.

**Interfaces:** produces `ReminderScheduler.plan(ctx, now: datetime) -> list[Reminder]`, `due(ctx, now: datetime) -> list[Reminder]`, `catch_up(ctx, now: datetime) -> dict | None`, `snooze(ctx, reminder_id: str, minutes: int, request_id: str)`, `skip(...)`; channels `InAppChannel`, `BrowserNotificationChannel`, and `GoogleCalendarChannel` behind `ReminderChannel`; `CalendarPort` with a Google implementation and a fake.

- [ ] Write frozen-clock tests: an accepted commission or a to-do with a due time produces one reminder; suggestions produce none; quiet hours defer delivery; a fourth action reminder on one day is held; snooze and skip work; three reminders that fell due while the worker was stopped produce one catch-up card and zero notifications; a missed reminder never produces a follow-up nag. With the fake calendar, assert creating, moving, and deleting a to-do creates, moves, and deletes exactly one event keyed by its ID, retries never duplicate events, only the dedicated "Assistant" calendar is touched, and disconnecting the calendar stops writes without deleting app records.
- [ ] Run `uv run pytest tests/test_reminders.py tests/test_calendar.py -q` and confirm failure.
- [ ] Implement deterministic scheduling in the worker (no model call), per-type routine intervals from Task 15, and the morning plan prompt that triggers Task 10's daily plan. Implement Google OAuth with the narrowest scope that can create and manage the app's own calendar, tokens stored locally outside exports, and a settings route to connect and revoke.
- [ ] Rerun tests, then connect a real Google account only with the owner present, create one test event in the "Assistant" calendar, delete it, and record the result.
- [ ] Commit with `feat: add reminders with calendar delivery`.

## Task 17: Web research and saving URLs as sources

**Files:** create `src/assistant/research/fetch.py`, extend `agent/tools.py` and `agent/providers/anthropic.py`, `tests/test_research.py`, `tests/test_url_sources.py`; register job handlers for study-guide preparation and research briefs.

**Interfaces:** produces provider server-tool support (`web_search`, `web_fetch`) through `ModelRequest.server_tools`; `PublicFetcher.fetch(url: str) -> SourceInput` for "save this URL as a source"; `prepare_study_guide(ctx, workspace_id: str, prompt: str, input_revision: str | None, request_id: str) -> Job`.

- [ ] Write tests asserting the interactive limits of two searches and three fetched pages per turn apply to provider server tools, their usage and per-call fees are reserved and reconciled through Task 4, and research is unavailable (not free) when pricing for those tools is unknown. For `PublicFetcher`, test a public URL redirecting to loopback/private IPv4/IPv6 and a DNS result changing before connection: all must be rejected; size, time, and type limits hold.
- [ ] Run `uv run pytest tests/test_research.py tests/test_url_sources.py -q` and confirm failure.
- [ ] Enable the provider's built-in web search and web fetch tools in the Anthropic adapter. Public fetch for saved URLs uses no browser cookies and pins/revalidates permitted resolved addresses through redirects and the actual connection. Study guides use the study_guide policy and shared renderer, may use general knowledge, and claim verification only with resolved citations.
- [ ] Rerun tests for unavailable search, exhausted budget, stale preparation inputs, and a cancelled study-guide job not replacing the current revision.
- [ ] Commit with `feat: add web research and URL sources`.

## Task 18: Product shell, onboarding, workspaces, and conversational experience

**Files:** adapt `web/src/App.tsx`; create `web/src/api/{client,contracts,stream}.ts`, `web/src/features/auth/Login.tsx`, `features/workspaces/WorkspaceShell.tsx`, `features/conversation/ConversationView.tsx`, `features/settings/SettingsView.tsx`, `features/me/Onboarding.tsx`, `features/inbox/InboxView.tsx`, `DESIGN.md`, `features/auth/__tests__/Login.test.tsx`, and `features/conversation/__tests__/ConversationView.test.tsx`. All abbreviated `features/` paths here are under `web/src/`.

**Interfaces:** produces typed API wrappers for the backend contracts, a workspace/thread selector, Tutor/Coach/Mentor controls, onboarding, the one inbox for assistant-filed items (accept or correct with one tap), settings (source folders, model tiers, daily cap, calendar connection, nudge types, quiet hours), voice input through browser speech-to-text, and a replay-safe stream client. Primary areas are Today, Workspaces, Library, Me, Settings; workspace subviews are Conversation, Material, Practice.

- [ ] Before UI code, follow applicable UI-design and frontend-testing skills and record the design context in DESIGN.md. Define empty/loading/error/streaming/stopped states and the 768/1280/1440 laptop layouts; 360 must stay usable.
- [ ] Write interaction tests asserting first run opens onboarding, loopback use shows no login, inbox items can be accepted or corrected in one action, draft preservation on a failed send, mode changes without history loss, and reconnect after last sequence without reposting a message. Run `npm --prefix web test -- --run` and verify the new behavior is absent.
- [ ] Implement the shell and conversation using selected Chatty client primitives. Replace companion-only controls with purpose-appropriate role/style/context controls. Keep activity summaries concise and do not show private model reasoning. A provider unavailable/budget exhausted state explains what remains usable.
- [ ] Run client tests/typecheck and verify the app through a browser, including keyboard focus, narrow layout, reduced motion, interrupted streaming, and refresh/login recovery. Record material visual or interaction issues and fix them before completion.
- [ ] Commit with `feat: add assistant workspace and conversation UI`.

## Task 19: Library, source folders, study guides, and note review UI

**Files:** create `web/src/features/library/{LibraryBrowser,NoteReader,NoteEditor}.tsx`, `web/src/features/sources/SourcesView.tsx`, `web/src/features/review/{ReviewMarks,ReviewPanel}.tsx`, `web/src/features/library/__tests__/LibraryStudio.test.tsx`, `web/src/features/review/__tests__/ReviewMarks.test.tsx`, `web/src/features/sources/__tests__/SourcesView.test.tsx`; extend `web/src/api/client.ts` for Tasks 7–9, 14, and 17.

**Interfaces:** consumes LibraryResult/SearchHit/source-location routes. Produces folder browsing with study guides and my notes visibly distinct, a my-note editor beside its study guide or source, inline review marks (red mistake, amber missed, blue clarity, green good, each with an icon and label so colour is never the only signal), accept-polished-version and dispute actions, source-folder status and scan reports, read/upload, study-guide preview, revision-aware editing, source inspection, and note/source links tied to the active conversation.

- [ ] Write tests asserting review marks render on the right spans with accessible labels, accepting the polished version shows the original as the previous revision, a disputed mark is shown as disputed, and the assistant offers no direct edit of a my note. Assert a moved note retains its URL, a stale editor preserves the user's unsaved text and offers reconciliation, and source links open the referenced revision. A preview frame must have an empty sandbox allowlist and must never mount source HTML through application markup. Missing references show a useful unavailable state.
- [ ] Run the feature tests and confirm failure, then implement the hierarchy/reader/editor/import views. Keep externally hosted publication out of V1 controls. Show original content and extracted context as distinct views when useful.
- [ ] Integrate note-draft and ingestion job states, cancellation, and failure recovery. Switching conversation/material views preserves selection and reader position.
- [ ] Run client tests/typecheck and inspect laptop widths and a narrow window in the browser using code blocks, long tables, malformed input, and a hostile HTML fixture. Confirm no active content gains access to parent state or app credentials.
- [ ] Commit with `feat: add study library and source studio UI`.

## Task 20: Today, practice, Me, reminders, and re-entry experience

**Files:** create `web/src/features/today/{TodayView,CommissionCard,ResumeCard,CatchUpCard,RecallCard}.tsx`, `web/src/features/practice/PracticeView.tsx`, `web/src/features/me/{MeView,AboutMe,RoutineSettings,ReflectionView,WeeklyCheckIn}.tsx`, `web/src/features/me/__tests__/MeView.test.tsx`, `web/src/features/conversation/ActionCard.tsx`, `web/src/features/today/__tests__/TodayView.test.tsx`, `web/src/features/practice/__tests__/PracticeView.test.tsx`; extend `web/src/api/client.ts` for Tasks 10–11 and 15–16.

**Interfaces:** consumes DailyPlan, ActionDraft, AttemptResult, Bookmark, and explicit action-transition APIs. Produces Today with learning and personal items together (commissions, due recall questions, personal suggestions and to-dos, the reminder catch-up card, the resume card), commission proposal/review, completion/deferral choices, attempt submission, feedback with its rubric and a dispute action, the useful / not-useful signal, browser notifications when enabled, and the Me view (About me with pending proposals, routine nudge settings, personal goals, reflections, weekly check-in).

- [ ] Write tests asserting a suggestion never appears as accepted work, a completion updates the visible task state, and refresh does not duplicate daily items. A 10-minute day displays only a fitting plan. A catch-up card offers shrink, defer, or drop per item. Pausing a goal or a nudge type takes one action. Personal items never appear inside a workspace's learning views. Changing to a smaller version requires a visible accepted-plan revision. An attempt without execution is not labelled tested or mastered.
- [ ] Run tests and confirm failure, then implement Today and Practice with reasons, effort, finish conditions, smaller versions, and evidence labels. Keep defer/drop choices easy to find and use neutral missed-work copy.
- [ ] Integrate the short resume card and conversational links back to prior attempts, notes, and commitments. Preserve text if feedback generation fails; the submitted attempt remains available.
- [ ] Run client tests/typecheck and browser-check keyboard flow, small-screen planning, midnight date changes, empty/zero-time days, and an interrupted attempt upload. Confirm no guilt/streak penalty or inflated mastery score is introduced.
- [ ] Commit with `feat: add commissions practice and return-to-work flows`.

## Task 21: Data lifecycle, backup/restore, and operator setup

**Files:** create `src/assistant/lifecycle/{export,deletion,restore,routes}.py`, `tests/test_data_lifecycle.py`, `docs/operations/{setup,backup-restore,hosting}.md`; extend Settings/CLI.

**Interfaces:** produces `ExportService.create(ctx, request_id: str) -> Job`, `DeletionService.apply(ctx, target_kind: str, target_id: str, request_id: str) -> dict`, `restore_backup(settings: Settings, archive: Path) -> None`, CLI `python -m assistant restore <archive>`, and the spec's lifecycle APIs. Restore is operator-only and performed while API/worker are stopped.

- [ ] Write tests exporting/restoring a small complete workspace and asserting source references, note revisions, actions, and evidence survive. Deletion must remove active retrieval and invalidate derived memory/bookmarks. Reject archive traversal/symlinks, missing referenced blobs, unknown schema versions, and a cancelled job attempting to resurrect deleted material.
- [ ] Run `uv run pytest tests/test_data_lifecycle.py -q` and confirm failure.
- [ ] Implement consistent SQLite/blob export with a manifest, integrity hashes, safe restore staging, backup-before-replacement, provenance-aware deletion, and explicit limits on exported/backup copy erasure. Retain prompt-free financial metadata as specified. Add startup health checks and orphan-blob maintenance with the seven-day grace period.
- [ ] Rerun tests and execute the documented demo backup/restore drill against disposable data. Document local use on the Mac, model tiers, daily cap setup, source-folder setup, Google Calendar connection and revocation, and the fact that a sleeping Mac does not run jobs (calendar events written ahead still reach the phone). Calendar tokens are excluded from exports; restoring does not restore calendar access.
- [ ] Commit with `feat: add data controls and recoverable operation`.

## Task 22: Release evaluation, scope coverage, and handoff

**Files:** extend `evals/v1/cases/` and `evals/v1/run.py` from Task 13; create `evals/v1/README.md`, `docs/release/v1-evidence.md`; revise README with actual run/test instructions.

**Interfaces:** `python -m evals.v1.run --demo` runs deterministic scripted cases with zero external calls; `--live --budget-usd <positive-decimal>` runs an explicitly bounded evaluation against configured providers. A live evaluation without both flags must refuse paid execution. The runner emits structured per-case outcomes and usage, not private transcript logs.

- [ ] Define at least 20 scripted cases covering ordinary explanation, source disagreement, no-source answers, hint/full-answer choice, duplicate commissions, reduced plans, referenced attempts, role continuity, note creation/edit conflicts, deleted context, tool limits, interrupted streams, unknown usage, re-entry, note review marks, recall intervals, source-folder change detection, reminders and catch-up, calendar event round trips (fake), mentor adaptation, crisis care, and personal-record separation. Human-reviewed live cases assess teaching usefulness separately from citation/software validity.
- [ ] Run the complete relevant checks: `uv run pytest -q`, `uv run ruff check src tests`, `npm --prefix web test -- --run`, `npm --prefix web run typecheck`, `npm --prefix web run build`, and the demo evaluation. Record commands, outputs, fixture sizes, environment, and unresolved limitations. Do not claim these checks passed during planning.
- [ ] Perform browser acceptance at 768/1280/1440 widths (and a usable 360), the disposable backup/restore drill, and a foreground/background budget race. Reconcile the spec §10 checklist against evidence and fix uncovered cases.
- [ ] Only after the operator configures providers and explicitly authorizes an evaluation budget, run the live sample. Record actual/incomplete costs and quality judgments; no promised per-session price is inferred from token limits alone. Reject release when a critical access, data-loss, double-charge, or unusable-workflow issue remains.
- [ ] Commit with `docs: record V1 release evidence and remaining decisions`. Present the results for review; deployment/publication is a separate requested action.

## Requirement-to-task coverage

| Requirement | Owner tasks |
| --- | --- |
| Independent source reuse (allowlist) and demo boot | 1 |
| Canonical durable storage, operation IDs, provenance | 2, 7 |
| Loopback access, optional login, workspaces, settings | 3, 18 |
| Shared budget limits, model tiers, and honest usage | 4, 5, 6, 12, 17 |
| Durable preparation, cancellation, ambiguous dispatch | 5, 12, 17 |
| Contextual streaming, prompt caching, stop, reconnect | 6, 9, 12, 18 |
| Study guides and my notes: hierarchy, history, safe reading | 7, 17, 19 |
| My-note review with marks, polished version, disputes | 14, 19 |
| Source folders (Web Notes reader), uploads, ingestion | 8, 19 |
| Relevant retrieval and real revision citations | 9, 12, 19 |
| Goals, suggestions, to-dos, commissions, weekly check-in | 10, 13, 20 |
| Attempts, recall, repair, disputes, bookmarks, About me, memory controls | 11, 13, 20, 21 |
| Coaching and mentor behavior quality with evals first | 13, 22 |
| Me mentor: onboarding, routine, suggestions, reflection, guardrails | 13, 15, 18, 20 |
| Reminders, catch-up, and Google Calendar delivery | 16, 20 |
| Bounded web research and URL sources | 17 |
| Export, restore, deletion, local operation | 21 |
| End-to-end quality, cost, laptop layouts, and release evidence | 22 |
| All ten capabilities beyond basic V1 forms | Roadmap V2–V5; no implicit V1 expansion |

## Implementation handoff

The independent review has been incorporated into this revision and the specification (revision 2). The owner reviews this revision before implementation. Then confirm the execution method and proceed task by task; future versions need their own detailed plans. The recommendation is native execution for the tightly connected V1 contracts, with the user's independent review before starting and a fresh review before release. No reviewer or subagent is started by this document.
