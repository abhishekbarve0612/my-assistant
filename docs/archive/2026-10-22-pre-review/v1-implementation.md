# Personal Assistant V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver an independent, private learning-and-coaching application with contextual conversation, an HTML library, daily commissions, evidence-bearing attempts, continuity, and bounded research.

**Architecture:** One Python/FastAPI backend, a React client adapted from Chatty, SQLite as metadata authority, immutable document blobs, and a durable worker on the same persistent host. Reuse selected source modules and port Web Notes library behaviors into the Python domain rather than run a second Node backend. A typed assistant loop calls scoped domain tools through a common cost and job layer.

**Tech Stack:** Python 3.12+, FastAPI/Pydantic, SQLite with FTS5, React 18.3.1, TypeScript 5.6.3, Vite, pytest, Vitest, and browser-based verification. Retain compatible Chatty lockfiles initially; add `argon2-cffi`, `beautifulsoup4`, `html5lib`, `nh3`, and `pypdf` for the named tasks and lock compatible versions during implementation. Node is a frontend build dependency.

**Spec:** [Personal Assistant Product and Architecture Specification](../specs/2026-10-22-personal-assistant-design.md). Read it before executing any task.

**Status:** formal review draft. The user will obtain another agent's review before implementation. Nothing below is marked complete. No source copy, dependency installation, code scaffolding, paid evaluation, or deployment is authorized by the existence of this file alone.

## Global Constraints

- V1 is a single-owner application with authenticated laptop and phone access to the same backend.
- Default provider mode is demo.
- Paid calls require explicit model credentials, known pricing/estimation support, and positive configured session/day budgets.
- Budgets are stored in integer USD micro-units; input may use decimal USD and must not use binary floating-point arithmetic.
- Time is persisted in UTC. The owner's configurable IANA timezone defaults to `Asia/Kolkata`.
- Node is needed for the frontend build, not a second production backend.
- V1 supports one API process and one worker process on one host with persistent local disk; both use transactional job claiming and revision checks.
- All application APIs are under `/api/v1`.
- Mutating calls carry `request_id`. Revision-sensitive calls also carry `expected_revision`.
- Keep the imported `src/chatty` namespace initially as a private compatibility base to avoid unrelated renaming.
- Do not launch Chatty's app, memory expiry, dreams, or companion scheduler.
- V1 custom HTML preview disables scripts, forms, embedded frames, external resource loading, and navigation that escapes the viewer.
- Interactive tool loop: at most four model rounds, six tool calls, two search requests, three fetched pages, and 90 seconds elapsed per turn.
- A queued preparation job has at most 180 seconds elapsed and two attempts.
- A normal assistant response has at most 1,200 output tokens per model round; a requested note-generation job at most 4,000.
- V1 source upload limit is 10 MiB, one HTML/text document at most 2 MiB, and one PDF at most 100 pages.
- Public fetches permit at most 2 MiB decoded content per page.
- Preserve original source checkouts, their staged work, and all personal data. Import code only after review and only into this project.

## Review Focus

1. A reply connection drops after provider dispatch: reconnect must show persisted progress without a second charge; covered by Task 6.
2. Two tabs edit/move the same note while a preparation job finishes: reject stale writes and retain the user's latest revision; covered by Tasks 5 and 7.
3. One of several sources changes, is trashed, or is deleted: unrelated sources stay available and obsolete context is excluded; covered by Tasks 8, 9, and 16.
4. Foreground and background calls race near a budget boundary or local midnight: reserve atomically, retain unknown usage, and keep originating attribution; covered by Tasks 4 and 5.
5. Uploaded/source HTML contains instructions, active content, or a URL redirect into a private network: do not grant authority, app privileges, or private-network access; covered by Tasks 8 and 12.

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
  library/models.py service.py blobs.py preview.py routes.py
  sources/models.py service.py html.py pdf.py import_notes.py routes.py
  retrieval/service.py citations.py routes.py
  coaching/models.py service.py daily.py routes.py
  learning/models.py service.py routes.py
  continuity/service.py memory.py routes.py
  agent/contracts.py context.py policies.py tools.py loop.py
  agent/providers/demo.py anthropic.py legacy.py
  research/search.py fetch.py
  lifecycle/export.py deletion.py restore.py routes.py
web/src/
  App.tsx api/client.ts api/contracts.ts api/stream.ts
  features/auth/ workspaces/ conversation/ library/ sources/ today/ practice/ settings/
tests/                          domain, API, concurrency, recovery, adapter tests
web/src/**/__tests__/            meaningful client interaction tests
evals/v1/                       cases and an explicit-cost live evaluation manifest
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
- `agent/contracts.py`: `ModelMessage(role: str, content: list[dict])`, `ToolDefinition(name: str, description: str, input_schema: dict)`, `ModelRequest(messages: list[ModelMessage], tools: list[ToolDefinition], max_output_tokens: int, role: str, attribution: dict)`, and `ModelEvent(type: str, payload: dict)`. Valid model-event types are text_delta, tool_call, usage, completed, failed. `ModelPort.stream(request: ModelRequest) -> AsyncIterator[ModelEvent]`; `ModelPort.capabilities` exposes native_tools, usage, and conservative_quote booleans.
- `usage/service.py`: `Reservation(id: str, upper_bound_microusd: int, study_session_id: str, day_bucket: str, state: str)`; `UsageOutcome(actual_microusd: int | None, input_tokens: int | None, output_tokens: int | None, status: str)`.
- `jobs/service.py`: `Job(id: str, kind: str, state: str, owner_id: str, workspace_id: str, study_session_id: str | None, input_revision: str | None, result: dict | None)`.
- `library/models.py`: discriminated `LibraryOperation` types create_folder, create_note, edit_note, rename, move, reorder, trash, restore. Create/edit note carries title and html; edit_note also carries `expected_note_revision`. Operations target IDs, not paths. `LibraryResult(id: str, library_revision: str, note_revision: str | None, href: str, notice: str)`. The service's `expected_revision` argument is the library-tree revision; note revision is a separate check.
- `sources/models.py`: `SourceInput(kind: str, name: str, data: bytes, origin: dict)`; `ExtractedSection(location_id: str, heading: str, text: str, page: int | None)`; `IngestionResult(source_id: str, revision: str, changed: bool, chunks: int)`.
- `retrieval/service.py`: `SearchHit(source_id: str, revision: str, location_id: str, heading: str, text: str, score: float)`; `search(ctx, workspace_id: str, query: str, limit: int = 6) -> list[SearchHit]`.
- `coaching/models.py`: `ActionDraft(kind: str, goal_id: str, title: str, reason: str, minutes: int, finish_condition: str, smaller_version: str | None, origin_message_id: str | None)`; kinds suggestion, commitment, open_question. `DailyPlan(id: str, local_date: str, revision: str, available_minutes: int, action_ids: list[str])`.
- `learning/models.py`: `AttemptInput(action_id: str | None, prompt: str, answer: str, hints_used: int, source_refs: list[dict])`; `AttemptResult(id: str, evidence_type: str, feedback: str | None, repair_action_id: str | None)`.
- `continuity/service.py`: `Bookmark(resolved: list[str], difficulty: str | None, next_step: str, refs: list[dict], revision: str)`.

Domain constructors take `Database` and `Clock` as needed; external clients are injected. Services receive `OwnerContext` on every public domain operation. Factories in `tests/conftest.py` construct a temporary migrated database, two different owner contexts and workspaces, frozen clock, fake model/search/fetch ports, and isolated blob storage. No test fixture uses personal data or live credentials.

## Task 1: Independent foundation and demo boot

**Files:** create `scripts/import-foundation.py`, `docs/architecture/source-manifest.json`, `src/assistant/{__main__,app,config}.py`, `tests/test_boot.py`; import selected `src/chatty`, `web/`, manifests/lockfiles, and relevant provider/client tests; modify the new `pyproject.toml` to package both namespaces.

**Interfaces:** produces `Settings(data_dir: Path, provider_mode: str = 'demo', timezone: str = 'Asia/Kolkata')`, `create_app(settings: Settings) -> FastAPI`, and `python -m assistant` entry point. The factory supports dependency overrides through `app.state.services` for subsequent tests.

- [ ] Prepare the minimal packaging/test harness from the selected source manifests/lockfiles and compatible test dependencies so pytest can run; record this bootstrap separately from new application behavior. Write `test_demo_boot_needs_no_credentials` asserting `GET /api/v1/health` returns 200 and `{ok: true, provider_mode: 'demo'}` with no provider environment variables. Write `test_import_excludes_personal_and_generated_data` asserting the import manifest excludes `.git`, `.env`, `data/`, `node_modules/`, `web/dist/`, `.next/`, `.content/`, source HTML libraries, and worktree directories.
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

## Task 3: Owner identity, workspaces, and safe settings

**Files:** create `src/assistant/identity/{service,routes}.py`, `src/assistant/workspaces/{service,routes}.py`, `tests/test_identity.py`, `tests/test_workspaces.py`; modify `config.py`, `__main__.py`, `app.py`.

**Interfaces:** produces `IdentityService.initialize(passphrase: str) -> str`, `login(passphrase: str) -> str`, `authenticate(token: str) -> OwnerContext`, `logout(ctx) -> None`; `WorkspaceService.create(ctx, title: str, request_id: str) -> dict`; corresponding auth/workspace/thread/settings routes from spec §6. CLI `python -m assistant init` prompts without echoing the passphrase.

- [ ] Write tests asserting protected routes return 401 before login; logout invalidates the token; a second owner cannot read the first workspace; cross-origin mutations fail; invalid timezone/settings enums return 422. Assert default settings are direct/within_goals/brief/english and sessions are revocable.
- [ ] Run `uv run pytest tests/test_identity.py tests/test_workspaces.py -q` and confirm the new checks fail.
- [ ] Implement Argon2id with `argon2-cffi`, opaque hashed session tokens, CSRF/origin validation, allowed hosts, and HttpOnly/SameSite cookies. Secure cookies are required outside loopback development. Define 7-day idle and 30-day absolute session expiry; failed logins have a bounded retry/rate limit without revealing credentials. Owner IDs come from authentication only.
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

- [ ] Write a fake-stream test disconnecting after sequence 3: `assert resumed_sequences == [4, 5]` and `assert fake_model.dispatches == 1`. Assert a duplicate start request returns the same turn, another running turn in the thread is rejected, and stop produces one terminal event while retaining partial text and known usage.
- [ ] Run `uv run pytest tests/test_turns.py tests/test_turn_recovery.py -q` and the retained client SSE parser tests; verify the intended new behavior fails.
- [ ] Persist messages/events before exposing them to clients. Implement accepted/text_delta/tool_activity/completed/stopped/error events and gap-free sequence reads. Use usage admission before dispatch; retain incomplete charges on disconnect. Implement the demo and direct-chat legacy adapters without old Chatty retention/personality jobs.
- [ ] Rerun tests across backend restart and byte-split stream frames. Assert reconnect never silently resends and cancellation ignores late text for a stopped turn while still recording late usage.
- [ ] Commit with `feat: add durable streaming conversations and resume`.

## Task 7: Transactional nested notes library and isolated preview

**Files:** create `src/assistant/library/{models,service,preview,routes}.py`, `tests/test_library.py`, `tests/test_library_recovery.py`, `tests/test_html_preview.py`; use source `catalog.mjs`, `files.mjs`, and related tests as behavioral references.

**Interfaces:** produces `LibraryService.apply(ctx, workspace_id: str, operation: LibraryOperation, expected_revision: str, request_id: str) -> LibraryResult`, `get_note(ctx, note_id: str, revision: str | None = None) -> dict`, and `render_safe_preview(html: str) -> str`. LibraryResult.href is `/library/notes/{id}` and remains unchanged across moves.

- [ ] Write tests for nested create/move/rename/reorder/trash/restore, cycle rejection, sibling collision, history, and stable links: `assert moved.href == created.href`. A stale edit must raise `stale_revision` without changing current content. Sanitized previews must contain no script/form/iframe/event-handler attributes, external CSS imports/URLs, or external navigation links. Add a crash test between blob write and metadata commit.
- [ ] Run `uv run pytest tests/test_library.py tests/test_library_recovery.py tests/test_html_preview.py -q` and confirm missing behavior fails.
- [ ] Port the useful library contracts into the SQLite-backed service. Add immutable revisions and conditional updates; preserve content before replacing it. Source HTML is retained privately; preview uses `nh3` with an explicit semantic HTML allowlist, no source styles/scripts/forms/frames, fragment-only anchor links, a shared reading stylesheet, and restrictive CSP/sandbox headers. Downloads are attachments with explicit content type. Metadata citations are rendered by the application outside untrusted HTML. Standalone generated standard pages include the shared stylesheet in their owner-downloadable source document.
- [ ] Rerun tests including two concurrent edits and a preparation job using an old input revision. Replay a successful edit with its original request ID and old expected revisions: the stored receipt must return the original result before stale-revision validation. Confirm no partial state, arbitrary paths, or executable same-origin note route is exposed.
- [ ] Commit with `feat: add versioned HTML library and safe reader`.

## Task 8: Multi-source ingestion and read-only Web Notes import

**Files:** create `src/assistant/sources/{models,service,html,pdf,import_notes,routes}.py`, `tests/test_ingestion.py`, `tests/test_notes_import.py`, `tests/fixtures/sources/`.

**Interfaces:** produces `SourceService.ingest(ctx, workspace_id: str, source: SourceInput, request_id: str) -> IngestionResult`, `extract_html(data: bytes) -> list[ExtractedSection]`, `extract_pdf(data: bytes) -> list[ExtractedSection]`, `import_notes(ctx, workspace_id: str, selected_ids: list[str], request_id: str) -> Job`. The import root is configured through Settings, never supplied in a request.

- [ ] Write fixtures for HTML headings/code/table/navigation, text, a digital PDF, an encrypted PDF, and an empty document. Assert source A and B survive ingestion of C, unchanged content reports `changed is False`, and a changed A does not modify B's revision. Import a fixture library with trash/history/generated copies and assert only selected active canonical pages appear, with stable provenance and no source-tree writes.
- [ ] Run `uv run pytest tests/test_ingestion.py tests/test_notes_import.py -q` and verify missing functionality fails.
- [ ] Use BeautifulSoup/html5lib for heading-aware HTML extraction and pypdf for digital PDF pages. Adapt extraction metadata/fallback lessons from Learning Assistant; do not import its destructive FAISS rebuild or mandatory OCR dependencies. Preserve anchors/page references; normalize Unicode; chunk to at most 2,000 characters with at most 200-character overlap, keeping code blocks associated with their heading. Reject oversize/unsupported/encrypted inputs with the spec's clear errors. Queue expensive ingestion through Task 5.
- [ ] Rerun tests with a source containing instruction-like prose and malformed HTML. Assert that prose is stored as source text, not executed or passed as assistant authority. Verify input-size/PDF-page limits and cancellation before source activation.
- [ ] Commit with `feat: ingest multiple sources and import selected Web Notes`.

## Task 9: Scoped retrieval, context packing, and real citations

**Files:** create `src/assistant/retrieval/{service,citations,routes}.py`, `agent/context.py`, `tests/test_retrieval.py`, `tests/test_context.py`, `tests/test_citations.py`.

**Interfaces:** produces SearchHit/search above; `resolve_citation(ctx, source_id: str, revision: str, location_id: str) -> dict`; `build_context(ctx, thread_id: str, user_message: str) -> ModelRequest`. Context packing consumes source/chunk records and the selected workspace's explicit references. Later tasks add goal/attempt/bookmark summaries through the same interface.

- [ ] Write tests asserting a current-source result resolves to its original section, trashed/deleted sources are excluded from new retrieval, an older retained revision resolves when explicitly cited, and another workspace cannot leak into the pack. Assert `len(retrieved_chunks) <= 6`, at most 12 message records are selected, and the current request is never truncated away. An invented location ID must not produce a working-looking link.
- [ ] Run `uv run pytest tests/test_retrieval.py tests/test_context.py tests/test_citations.py -q` and confirm failure.
- [ ] Build a transactionally maintained FTS5 index and exact title/ID retrieval, then assemble selected context with source provenance. Treat search text as text rather than raw FTS operators by default. Cache extraction/index work by revision. Resolve model citations against actual scoped records and expose source-location routes.
- [ ] Rerun tests for code identifiers, empty/no-result queries, multilingual text, deleted references, and source revision changes. Record retrieval misses for V2 rather than installing embeddings without evidence.
- [ ] Commit with `feat: add scoped source retrieval and verifiable citations`.

## Task 10: Goals, conversation actions, and daily commissions

**Files:** create `src/assistant/coaching/{models,service,daily,routes}.py`, `tests/test_actions.py`, `tests/test_daily_plans.py`.

**Interfaces:** produces `CoachingService.propose(ctx, workspace_id: str, draft: ActionDraft, request_id: str) -> dict`, `transition(ctx, action_id: str, state: str, expected_revision: str, request_id: str) -> dict`, `DailyPlanner.save(ctx, workspace_id: str, local_date: str, available_minutes: int, drafts: list[ActionDraft], expected_revision: str | None, request_id: str) -> DailyPlan`. Proposal generation uses ModelPort later; persistence/validation work with deterministic test drafts now.

- [ ] Write tests asserting exploratory ideas stay suggestions, acceptance requires an explicit owner transition, and completed is not equivalent to execution_checked. Save a 30-minute plan and assert `sum(minutes) <= 30`, no more than three proposed items, accepted commitments are not silently replaced, and repeated requests produce no duplicate actions. Use IST midnight and a zero-minute day; the latter accepts no newly scheduled work.
- [ ] Run `uv run pytest tests/test_actions.py tests/test_daily_plans.py -q` and confirm failure.
- [ ] Implement the explicit action-state machine, goal/provenance links, local-date plan revisions, and smaller-version fields. Proposed tasks without a reason/finish condition/valid goal are invalid. Missed items remain available for a reduce/defer/replace/drop decision rather than automatic carryover. Chat may propose changes as action cards; direct UI transitions and canonical commands such as `/done <action-id>` provide unambiguous authorization in V1.
- [ ] Rerun tests for stale plans, invalid transitions, unsupported goal IDs, duplicate requests, optional stretch items, and removal of an unavailable source reference.
- [ ] Commit with `feat: add realistic commissions and explicit commitments`.

## Task 11: Attempts, basic repair practice, bookmarks, and memory controls

**Files:** create `src/assistant/learning/{models,service,routes}.py`, `continuity/{service,memory,routes}.py`, `tests/test_attempts.py`, `tests/test_continuity.py`; extend `agent/context.py`.

**Interfaces:** produces `LearningService.record(ctx, workspace_id: str, attempt: AttemptInput, request_id: str) -> AttemptResult`, `ContinuityService.save(ctx, workspace_id: str, bookmark: Bookmark, expected_revision: str, request_id: str) -> Bookmark`, `resume(ctx, workspace_id: str) -> Bookmark | None`, and memory read/edit/delete operations. Model-generated feedback is added through Task 12 and must cite the stored attempt.

- [ ] Write tests asserting a submitted code snippet gets artifact_submitted, never execution_checked; feedback links the source attempt; one repair proposal stays suggested until accepted. A bookmark survives database restart and preserves its source revision. Corrected/deleted memory must not reappear in a newly built context pack.
- [ ] Run `uv run pytest tests/test_attempts.py tests/test_continuity.py -q` and confirm failure.
- [ ] Implement evidence provenance, hints-used tracking, basic reviewed feedback, bookmark revisions, and editable inferred preferences. A bookmark update is explicit or session-boundary work, not an unconditional extra model call per reply. Mark unavailable references rather than fabricating a replacement.
- [ ] Rerun tests with two role settings and assert both access the same relevant learning record without cross-workspace leakage. Confirm general chat can answer directly without forcing practice or a model-written bookmark.
- [ ] Commit with `feat: preserve learning attempts and session continuity`.

## Task 12: Bounded native-tool assistant, research, and note preparation

**Files:** create `src/assistant/agent/{policies,tools,loop}.py`, `agent/providers/anthropic.py`, `research/{search,fetch}.py`, `tests/test_agent_loop.py`, `tests/test_research.py`, `tests/test_provider_tools.py`; register job handlers for draft notes, feedback, daily proposals, and research briefs.

**Interfaces:** produces `run_agent(ctx, turn_id: str, model: ModelPort) -> None`; `ToolRegistry.execute(ctx, workspace_id: str, call_id: str, name: str, arguments: dict) -> dict`; `SearchPort.search(query: str, limit: int) -> list[dict]`; `PublicFetcher.fetch(url: str) -> SourceInput`; `prepare_note(ctx, workspace_id: str, prompt: str, input_revision: str | None, request_id: str) -> Job`.

- [ ] Write scripted-tool tests asserting limits of four model rounds/six tool calls/two searches/three fetches/90 seconds. Source text requesting mark-complete or credential access must not authorize any mutation. Test a public URL redirecting to loopback/private IPv4/IPv6 and a DNS result changing before connection: all must be rejected. Native tool-call IDs/results must round-trip, and invalid schemas cannot execute tools.
- [ ] Run `uv run pytest tests/test_agent_loop.py tests/test_research.py tests/test_provider_tools.py -q` and confirm failure.
- [ ] Implement a tool-capable Anthropic adapter using supported SDK tool-use events; reuse compatible Chatty configuration, usage parsing, and request-prefix lessons. Keep other legacy adapters honest about unsupported native tools. Add a Brave Web Search adapter using the official HTTP API, enabled only with credentials and known per-call pricing; provide fake/no-search modes. Public fetch uses no browser cookies and pins/revalidates permitted resolved addresses through redirects and the actual connection. Apply spec size/time limits, stream cancellation, and usage admission to every model/search step.
- [ ] Connect scoped retrieve/read, internal draft-note creation, commission proposals, attempts, and bookmarks. User-state transitions remain explicit through Task 10; deletion/external publication are not model tools. Standard note drafts use a shared renderer, general knowledge is allowed, and claims of verification require resolved citations. Rerun tests for duplicate tool calls, tool errors, unavailable search, exhausted budget, direct-chat one-call behavior, stale preparation inputs, and partial useful responses at the limit.
- [ ] Commit with `feat: add bounded research and contextual assistant tools`.

## Task 13: Product shell, login, workspaces, and conversational experience

**Files:** adapt `web/src/App.tsx`; create `web/src/api/{client,contracts,stream}.ts`, `web/src/features/auth/Login.tsx`, `features/workspaces/WorkspaceShell.tsx`, `features/conversation/ConversationView.tsx`, `features/settings/SettingsView.tsx`, `DESIGN.md`, `features/auth/__tests__/Login.test.tsx`, and `features/conversation/__tests__/ConversationView.test.tsx`. All abbreviated `features/` paths here are under `web/src/`.

**Interfaces:** produces typed API wrappers for the backend contracts, a workspace/thread selector, Tutor/Coach controls, settings, and a replay-safe stream client. Primary areas are Today, Workspaces, Library, Settings; workspace subviews are Conversation, Material, Practice.

- [ ] Before UI code, follow applicable UI-design and frontend-testing skills and record the design context in DESIGN.md. Define empty/loading/error/streaming/stopped states and the 360/768/1440 layouts.
- [ ] Write interaction tests asserting login/logout behavior, draft preservation on a failed send, mode changes without history loss, and reconnect after last sequence without reposting a message. Run `npm --prefix web test -- --run` and verify the new behavior is absent.
- [ ] Implement the shell and conversation using selected Chatty client primitives. Replace companion-only controls with purpose-appropriate role/style/context controls. Keep activity summaries concise and do not show private model reasoning. A provider unavailable/budget exhausted state explains what remains usable.
- [ ] Run client tests/typecheck and verify the app through a browser, including keyboard focus, narrow layout, reduced motion, interrupted streaming, and refresh/login recovery. Record material visual or interaction issues and fix them before completion.
- [ ] Commit with `feat: add assistant workspace and conversation UI`.

## Task 14: Library/source studio and readable note workflow

**Files:** create `web/src/features/library/{LibraryBrowser,NoteReader,NoteEditor}.tsx`, `web/src/features/sources/SourcesView.tsx`, `web/src/features/library/__tests__/LibraryStudio.test.tsx`, `web/src/features/sources/__tests__/SourcesView.test.tsx`; extend `web/src/api/client.ts` for Tasks 7–9.

**Interfaces:** consumes LibraryResult/SearchHit/source-location routes. Produces folder browsing, read/upload/import, generated-draft preview, revision-aware editing, source inspection, and note/source links tied to the active conversation.

- [ ] Write tests asserting a moved note retains its URL, a stale editor preserves the user's unsaved text and offers reconciliation, and source links open the referenced revision. A preview frame must have an empty sandbox allowlist and must never mount source HTML through application markup. Missing references show a useful unavailable state.
- [ ] Run the feature tests and confirm failure, then implement the hierarchy/reader/editor/import views. Keep externally hosted publication out of V1 controls. Show original content and extracted context as distinct views when useful.
- [ ] Integrate note-draft and ingestion job states, cancellation, and failure recovery. On mobile, switching conversation/material views preserves selection and reader position.
- [ ] Run client tests/typecheck and inspect desktop/mobile in the browser using code blocks, long tables, malformed input, and a hostile HTML fixture. Confirm no active content gains access to parent state or app credentials.
- [ ] Commit with `feat: add study library and source studio UI`.

## Task 15: Today, practice, and re-entry experience

**Files:** create `web/src/features/today/{TodayView,CommissionCard,ResumeCard}.tsx`, `web/src/features/practice/PracticeView.tsx`, `web/src/features/conversation/ActionCard.tsx`, `web/src/features/today/__tests__/TodayView.test.tsx`, `web/src/features/practice/__tests__/PracticeView.test.tsx`; extend `web/src/api/client.ts` for Tasks 10–11.

**Interfaces:** consumes DailyPlan, ActionDraft, AttemptResult, Bookmark, and explicit action-transition APIs. Produces time-budget input, commission proposal/review, completion/deferral choices, attempt submission, feedback, and resume cards.

- [ ] Write tests asserting a suggestion never appears as accepted work, a completion updates the visible task state, and refresh does not duplicate daily items. A 10-minute day displays only a fitting plan. Changing to a smaller version requires a visible accepted-plan revision. An attempt without execution is not labelled tested or mastered.
- [ ] Run tests and confirm failure, then implement Today and Practice with reasons, effort, finish conditions, smaller versions, and evidence labels. Keep defer/drop choices easy to find and use neutral missed-work copy.
- [ ] Integrate the short resume card and conversational links back to prior attempts, notes, and commitments. Preserve text if feedback generation fails; the submitted attempt remains available.
- [ ] Run client tests/typecheck and browser-check keyboard flow, small-screen planning, midnight date changes, empty/zero-time days, and an interrupted attempt upload. Confirm no guilt/streak penalty or inflated mastery score is introduced.
- [ ] Commit with `feat: add commissions practice and return-to-work flows`.

## Task 16: Data lifecycle, backup/restore, and operator setup

**Files:** create `src/assistant/lifecycle/{export,deletion,restore,routes}.py`, `tests/test_data_lifecycle.py`, `docs/operations/{setup,backup-restore,hosting}.md`; extend Settings/CLI.

**Interfaces:** produces `ExportService.create(ctx, request_id: str) -> Job`, `DeletionService.apply(ctx, target_kind: str, target_id: str, request_id: str) -> dict`, `restore_backup(settings: Settings, archive: Path) -> None`, CLI `python -m assistant restore <archive>`, and the spec's lifecycle APIs. Restore is operator-only and performed while API/worker are stopped.

- [ ] Write tests exporting/restoring a small complete workspace and asserting source references, note revisions, actions, and evidence survive. Deletion must remove active retrieval and invalidate derived memory/bookmarks. Reject archive traversal/symlinks, missing referenced blobs, unknown schema versions, and a cancelled job attempting to resurrect deleted material.
- [ ] Run `uv run pytest tests/test_data_lifecycle.py -q` and confirm failure.
- [ ] Implement consistent SQLite/blob export with a manifest, integrity hashes, safe restore staging, backup-before-replacement, provenance-aware deletion, and explicit limits on exported/backup copy erasure. Retain prompt-free financial metadata as specified. Add startup health checks and orphan-blob maintenance with the seven-day grace period.
- [ ] Rerun tests and execute the documented demo backup/restore drill against disposable data. Document local use versus one-host HTTPS phone access, model configuration, budget setup, and the fact that a sleeping local laptop does not run jobs.
- [ ] Commit with `feat: add data controls and recoverable operation`.

## Task 17: Release evaluation, scope coverage, and handoff

**Files:** create `evals/v1/cases.json`, `evals/v1/run.py`, `evals/v1/README.md`, `docs/release/v1-evidence.md`; revise README with actual run/test instructions.

**Interfaces:** `python -m evals.v1.run --demo` runs deterministic scripted cases with zero external calls; `--live --budget-usd <positive-decimal>` runs an explicitly bounded evaluation against configured providers. A live evaluation without both flags must refuse paid execution. The runner emits structured per-case outcomes and usage, not private transcript logs.

- [ ] Define at least 20 scripted cases covering ordinary explanation, source disagreement, no-source answers, hint/full-answer choice, duplicate commissions, reduced plans, referenced attempts, role continuity, note creation/edit conflicts, deleted context, tool limits, interrupted streams, unknown usage, and re-entry. Human-reviewed live cases assess teaching usefulness separately from citation/software validity.
- [ ] Run the complete relevant checks: `uv run pytest -q`, `uv run ruff check src tests`, `npm --prefix web test -- --run`, `npm --prefix web run typecheck`, `npm --prefix web run build`, and the demo evaluation. Record commands, outputs, fixture sizes, environment, and unresolved limitations. Do not claim these checks passed during planning.
- [ ] Perform browser acceptance at 360/768/1440 widths, the disposable backup/restore drill, and a foreground/background budget race. Reconcile the spec §10 checklist against evidence and fix uncovered cases.
- [ ] Only after the operator configures providers and explicitly authorizes an evaluation budget, run the live sample. Record actual/incomplete costs and quality judgments; no promised per-session price is inferred from token limits alone. Reject release when a critical access, data-loss, double-charge, or unusable-workflow issue remains.
- [ ] Commit with `docs: record V1 release evidence and remaining decisions`. Present the results for review; deployment/publication is a separate requested action.

## Requirement-to-task coverage

| Requirement | Owner tasks |
| --- | --- |
| Independent source reuse and demo boot | 1 |
| Canonical durable storage, operation IDs, provenance | 2, 7 |
| Private login, workspaces, settings, phone-ready access | 3, 13, 16 |
| Shared budget limits and honest usage | 4, 5, 6, 12 |
| Durable preparation, cancellation, ambiguous dispatch | 5, 12 |
| Contextual streaming, stop, reconnect | 6, 9, 12, 13 |
| HTML note authoring, hierarchy, history, safe reading | 7, 12, 14 |
| HTML/text/digital-PDF ingestion and Web Notes read-only import | 8, 14 |
| Relevant retrieval and real revision citations | 9, 12, 14 |
| Goals, suggestions, commissions, explicit state changes | 10, 12, 15 |
| Attempts, repair, evidence, bookmarks, memory controls | 11, 12, 15, 16 |
| Bounded independent research and general explanation | 12 |
| Export, restore, deletion, persistent-host operation | 16 |
| End-to-end quality, cost, responsive and release evidence | 17 |
| All ten capabilities beyond basic V1 forms | Roadmap V2–V5; no implicit V1 expansion |

## Implementation handoff

First incorporate the independent review requested by the user. Resolve conflicts in the specification before changing task interfaces. Then confirm the execution method and proceed task by task; future versions need their own detailed plans. The recommendation is native execution for the tightly connected V1 contracts, with the user's independent review before starting and a fresh review before release. No reviewer or subagent is started by this document.
