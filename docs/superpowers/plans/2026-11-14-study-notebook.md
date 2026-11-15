# Study Notebook Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a typing-first study notebook with durable rich writing, reviewed assistant changes and faithful clean/handwritten exports.

**Architecture:** Notebook pages remain owner-authored Library notes. A versioned rich document and its safe HTML/search projection commit in one SQLite transaction; recoverable draft checkpoints sit ahead of immutable revisions. A separate job proposes validated document patches, and only an explicit owner acceptance changes a page.

**Tech Stack:** Existing Python 3.12+/FastAPI/SQLite/blob store and React 18/TypeScript/Vite; Tiptap 3 community editor extensions; existing model policies, spending controls and jobs; locally bundled Kalam font for optional handwritten presentation.

**Spec:** [Approved Study Notebook design](../specs/2026-11-14-study-notebook-design.md).

**Status:** plan for review. Design approval authorizes this planning work, not execution of the tasks below. No implementation, dependency installation or paid evaluation was performed to prepare it.

## Global Constraints

- “Input is typing and pasting only.” Pen/stylus input, ink recognition and a drawing canvas are excluded.
- “The assistant worker may never mutate a `my_note` directly.”
- “Routine assistance creates neither mastery evidence, a learning attempt nor recall proposals.”
- “Retain the existing 2 MiB rendered-document ceiling and cap canonical JSON at 2 MiB too.”
- “Persist editor transactions locally per owner/workspace/page/device, debounced by at most 300 ms.”
- “After a 750 ms typing pause, checkpoint the full canonical draft to the host using a conditional draft revision.”
- “During continuous typing, checkpoint at least every 5 seconds when connected.”
- Commit changed acknowledged drafts at the next 30-second boundary, or immediately for explicit save, assistance, export or page switch.
- “Unknown versions open read-only with export access; do not overwrite them with a degraded document.”
- “No action runs on typing, selection, page load or polling.” This concerns model assistance; ordinary draft saving is automatic.
- “Source deletion or loss of access disables new use and marks affected citations unavailable; existing owner writing remains.”
- “First release is accepted only after all three slices”: reliable writing, reviewed assistance, and presentation/export.
- OCR, flashcards/revision preparation and notebook-to-engine generated guides are follow-on scope. Do not implement them here.
- Preserve `/write`, Letters, `/notes` article generation and existing Library links. Source-app checkouts and personal notes repositories are read-only references.

## Review Focus

1. Crash between HTML publication and editable-document metadata: either everything commits or nothing becomes current (Tasks 2, 9).
2. A lost response followed by newer typing or a second device: exact replay preserves both branches and never clears newer edits (Tasks 3, 4).
3. Emoji/combining characters, duplicate quotations and partial acceptance: replacements address the intended range and cannot drift into another occurrence (Tasks 1, 6, 7).
4. A source is deleted or moved out of access during a model call: late publication/acceptance must not expose a fresh source-derived result (Tasks 6, 7, 9).
5. Hostile/oversized clipboard content and an unknown document version: keep the current draft intact; provide readable fallback/export without executable content (Tasks 1, 4, 8).

---

## Execution preparation

Read README.md, AGENTS.md, the approved spec and its independent review before executing.
Use CodeGraph for structural lookups. Check the actual working tree and preserve any
unrelated changes. Create an isolated implementation workspace through the normal
worktree workflow at execution time; no worktree is needed merely to read this plan.

Native execution is recommended: the ten tasks share the same document, transaction
and recovery contracts. Implement one task at a time with focused checks, followed by an
independent whole-change review. If the owner chooses subagent-driven execution, use the
same dependency order and interfaces; shared files must not be edited concurrently.

Before Task 4 product UI code, use the required interface-design workflow to prepare and
review a notebook screen, focus state and suggestion-review state in the existing design
system. Maintain root `DESIGN.md`. The approved product behavior governs those mockups;
visual exploration must not add scope. Rendered browser verification remains required.

## Planning choices and shared contracts

### Editor, font and scope

Use Tiptap's headless React integration and community extensions, without its paid AI,
review, conversion, collaboration or hosting services. Native editor transactions provide
selection/undo history; notebook assistance remains in this application's backend.
Use StarterKit plus community table, details, image, text-style/color, highlight and
code-block-lowlight extensions. Disable StarterKit's code block when replacing it.
Use a small explicit language set: plain text, JavaScript, TypeScript, Python, SQL,
JSON, HTML, CSS and shell. Unknown languages retain their literal code as plain text.

During Task 4 resolve a mutually compatible stable 3.x release, verify React 18 peer
support and pin exact package versions in package.json/package-lock.json. Do not mix
extension majors. Add `lowlight` for code coloring; retain existing `highlight.js`.

Bundle unmodified Kalam Regular/Bold and OFL.txt from a pinned google/fonts commit under
`src/assistant/notebooks/assets/`. Record upstream commit and SHA-256 values in
`assets/README.md`. The backend serves these fixed assets for the editor and embeds
their bytes in standalone HTML. Font fallback handles missing glyphs; code stays monospace.

Primary references checked while planning:
[React integration](https://tiptap.dev/docs/editor/getting-started/install/react),
[StarterKit](https://tiptap.dev/docs/editor/extensions/functionality/starterkit),
[tables](https://tiptap.dev/docs/editor/extensions/nodes/table),
[details](https://tiptap.dev/docs/editor/extensions/nodes/details),
[code coloring](https://tiptap.dev/docs/editor/extensions/nodes/code-block-lowlight),
[Kalam source/license](https://github.com/google/fonts/tree/main/ofl/kalam).

### Document contract (Task 1 produces both language versions)

`NotebookDocument` has `schema_version: 1`, `title: string`, `content: EditorNode`,
`annotations: Annotation[]`, `sources: SourceAttachment[]`, `origins: Origin[]`.
`content` is an allowlisted Tiptap/ProseMirror JSON tree rooted at `doc`. Non-text nodes
have unique `attrs.block_id` values. Unknown node types, attributes or schema versions
cannot enter a write. Only integer numeric attributes are allowed. IDs are UUID hex.
The title may be empty in a draft; a first commit supplies a collision-safe Untitled
title and returns the normalized document so editor and Library title stay identical.

Allowed study nodes: `definition`, `example`, `comparison`, `formula`, `commonMistake`,
`question`; these are rich-content containers rather than engine `note_builds` blocks.
Annotations carry `id`, label, body, `anchor` or null, quoted context and origin. Anchors
carry block ID, exact quote and optional range. Source attachments carry a label,
optional URL/page/timestamp and optional `source_id/revision/location_id`. A URL-only
attachment is never readable evidence. Origin records distinguish owner text, source
quotations and accepted assistant patches; owner edits preserve the original origin.

All cross-language text offsets use Unicode scalar values, not UTF-16 code units or
ProseMirror positions. The editor bridge converts these explicitly. No text normalization
is performed on code or target quotes. Canonical hash is SHA-256 of UTF-8 JSON with
sorted object keys, compact separators and unescaped Unicode; shared fixtures pin its
exact output. Reject unpaired surrogates and duplicate block IDs. Bounds: 2 MiB canonical
bytes, 2 MiB rendered bytes, depth 32 and 10,000 nodes. Images use bounded inline PNG,
JPEG or WebP data, never remote URLs, SVG or arbitrary data MIME types.

Named color tokens: `default`, `red`, `amber`, `green`, `blue`, `purple`; highlight
tokens: `none`, `yellow`, `green`, `blue`, `pink`. The server emits only fixed semantic
classes. Task 4 records contrast-tested light/dark values in DESIGN.md.

### Persistence (Task 2 creates migration 1460)

Version 1460 is unused in the inspected checkout. Confirm it remains unallocated before
execution; if another feature claims it, reserve a new unused version and update this
plan before applying a migration. Add `notebooks/schema.py` to core migrations.

All new tables have owner/workspace columns and applicable cascade foreign keys:

- `notebooks`: registered `root_id` (Library folder, unique), scope, `is_unfiled`, timestamps.
  Enforce one active Unfiled registration per workspace and no overlapping roots.
- `notebook_pages`: `note_id` (Library node, primary key), scope, optional original-note
  reference for explicit conversion, timestamps. Moving outside a root removes notebook
  membership by ancestry, not its editable representation or document history.
- `notebook_documents`: `note_revision` (primary key), `note_id`, scope, `schema_version`,
  `blob_digest`, `document_hash`, timestamps. One row for every notebook content revision.
- `notebook_drafts`: `(owner_id, workspace_id, page_id)` primary key, current checkpoint
  ID/revision, expected committed-note revision, parent ID and last writer device ID.
  `page_id` exists before its Library node does; do not require a premature note FK.
- `notebook_checkpoints`: immutable checkpoint ID, scope/page ID, sequence revision,
  document `blob_digest/hash`, base note revision, parent ID, device ID and timestamp.
  Committing names a particular checkpoint, not whatever draft is latest when it arrives.
- `notebook_assistance`: ID (same as job ID, without a jobs FK), scope/page/revision,
  action, snapshot/result blob digests, target/source manifests, coverage, state,
  accepted patch IDs, residual document hash and revision counter. Completed results
  survive export without the jobs table.
- `notebook_assistance_events`: ID, assistance ID, scope/page ID, accept/dismiss action,
  patch IDs, before/after hashes, resulting note revision and timestamp. These are
  durable provenance, not a replacement for operation receipts.

Use existing blob-column naming so lifecycle discovery includes every document/snapshot
and result. Checkpoints are retained in this first release; do not introduce automatic
checkpoint deletion that can invalidate uncertain commits. Deduplicate identical content
by digest. Record this storage tradeoff in delivery evidence for a later retention policy.

### Service and API contracts

New Python types live in `notebooks/models.py`; shared frontend types live in
`web/src/api/notebooksTypes.ts`. Commands are Pydantic models with extra fields forbidden.
Every mutation has `request_id`; recovery replays its exact payload with transport replay
disabled by default. Domain conflicts use existing `stale_revision`, `conflict`,
`request_id_conflict`, `not_found`, `invalid` and `too_large` codes.

`PageState` returns `page_id`, `workspace_id`, `note_revision: string|null`,
`draft_revision: int`, `checkpoint_id: string|null`, `document`, `document_hash`,
`parent_id`, `read_only`, `representation: "notebook"` and Library history metadata.
Unknown-schema reads return a raw-document download and safe saved HTML; consumers must
not coerce them into a schema-1 document.
`NotebookIndex` contains `library_revision`, registrations, typed tree entries and recent
page summaries; creation commands use that returned tree revision.

All API paths below are relative to the existing `/api/v1` prefix:

| Route | Command / result | Task |
| --- | --- | --- |
| GET `/workspaces/{wid}/notebooks` | registrations, typed tree entries and recent pages | 3 |
| POST `/workspaces/{wid}/notebooks` | `RegisterNotebook(root_id|null, title|null, expected_tree_revision, request_id)` → registration | 3 |
| GET `/workspaces/{wid}/notebooks/drafts` | recoverable host draft summaries | 3 |
| GET/PUT `/workspaces/{wid}/notebooks/pages/{pid}/draft` | read / `Checkpoint(document, base_draft_revision, expected_note_revision, parent_id, device_id, request_id)` → PageState | 3 |
| POST `/workspaces/{wid}/notebooks/pages/{pid}/commit` | `Commit(checkpoint_id, expected_note_revision, expected_tree_revision|null, request_id)` → PageState | 3 |
| GET `/notebooks/pages/{pid}` | committed document, optional `revision` | 3 |
| POST `/notebooks/pages/{pid}/restore` | `Restore(revision, base_draft_revision, expected_note_revision, request_id)` → PageState/new current revision | 5 |
| POST `/notebooks/conversion-preview` | `Preview(note_id, revision)` → proposed document, warnings, original reference; no mutation/model | 5 |
| POST `/workspaces/{wid}/notebooks/convert` | `Convert(note_id, revision, page_id, parent_id, expected_tree_revision, request_id)` → new copy | 5 |
| POST `/notebooks/pages/{pid}/assist-estimate` | action, explicit scope/selection, saved revision → bounded input manifest and price estimate; no dispatch | 6 |
| POST `/notebooks/pages/{pid}/assistance` | `Assist(action, note_revision, document_hash, scope, selection|null, instruction, source_refs, request_id)` → existing Job | 6 |
| GET `/notebooks/pages/{pid}/assistance` | stored results and relevant job identities | 6 |
| GET `/notebooks/assistance/{aid}` | result, coverage, patches and current stale state | 6 |
| POST `/notebooks/assistance/{aid}/decisions` | `Decide(action, patch_ids, expected_result_revision, base_draft_revision, expected_note_revision, document_hash, request_id)` → updated result and optional PageState | 7 |
| GET `/notebooks/pages/{pid}/presentation` | saved `revision` + `style=clean|handwritten`, inert HTML | 8 |
| GET `/notebooks/pages/{pid}/export` | saved revision/style, self-contained HTML attachment | 8 |
| POST `/notebooks/pages/{pid}/pdf` | saved revision/style, explicit local PDF generation or `pdf_unavailable` | 8 |

`scope` is `selection` or `page`; a selection supplies block IDs and exact scalar offsets/
quotes. Missing selection for selection scope is invalid. PUT draft can create only an
uncommitted draft; initial base revision is 0. First nonempty commit creates a `my_note`
using the same client-generated page ID. Extend `CreateNote` with optional validated
`note_id`; existing callers still get a generated ID. A conflicting ID is never adopted.
Empty drafts may checkpoint but cannot create an empty Library note. An already saved
page intentionally cleared to empty stays as a recoverable draft until content is added
or the owner chooses Trash; explain why it has no empty committed revision.

## File ownership map

New backend package `src/assistant/notebooks/`:
`document.py` (pure validation/hash/text), `render.py` (deterministic safe projection),
`models.py` (commands/DTOs), `schema.py` (migration), `service.py` (registration/commit),
`drafts.py` (conditional checkpoints), `routes.py` (API), `conversion.py` (legacy preview),
`patches.py` (pure validated edits), `assistance.py` (requests/results/decisions),
`jobs.py` (model job), `assistance_schema.py` (output checks), `presentation.py`
(font/print/export), `lifecycle.py` (privacy/source availability), `assets/` (font/license).

New frontend feature `web/src/features/notebooks/`:
`NotebookView.tsx`, `NotebookNavigation.tsx`, `NotebookPage.tsx`, `NotebookEditor.tsx`,
`NotebookToolbar.tsx`, `NotebookAnnotations.tsx`, `NotebookSources.tsx`,
`NotebookAssistance.tsx`, `NotebookPresentation.tsx`, `document.ts`, `editorSchema.ts`,
`selection.ts`, `clipboard.ts`, `localDrafts.ts`, `useNotebookDraft.ts`, `notebooks.css`.
Frontend API: `web/src/api/notebooks.ts`, `notebooksTypes.ts`, `fakeNotebooks.ts`.
Tests are named in their owning tasks; shared cross-language fixtures live in
`tests/fixtures/notebooks/`.

Existing integration points: `library/models.py`, `library/service.py`,
`library/preview.py`, `library/review.py`, `core/migrations.py`, `app.py`, `features.py`,
`agent/policies.py`, `lifecycle/tables.py`, `lifecycle/deletion.py`, `sources/service.py`,
`web/src/router.ts`, `api/contracts.ts`, `api/fake.ts`, `features/library/LibraryStudio.tsx`,
`features/review/ReviewPanel.tsx`, `features/workspaces/WorkspaceShell.tsx`.
Do not add routes/components to unrelated large files beyond these integration seams.

## Task 1: Canonical documents and faithful projections

**Files:** Create `src/assistant/notebooks/{__init__,document,render,models}.py`,
`web/src/api/notebooksTypes.ts`, `web/src/features/notebooks/{document,selection}.ts`,
`tests/test_notebook_documents.py`, `tests/fixtures/notebooks/{rich,unicode,code,invalid}.json`,
`web/src/features/notebooks/__tests__/document.test.ts`. Modify `src/assistant/library/preview.py`.

**Interfaces:** Produce `validate_document(value: dict) -> NotebookDocument`,
`canonical_bytes(document) -> bytes`, `document_hash(document) -> str`,
`document_text(document) -> str`, `render_document(document) -> str` and matching frontend
`validateDocument(value: unknown): NotebookDocument`, `canonicalBytes(document): Uint8Array`.
`selection.ts` produces `editorSelectionToTarget(editor): SelectionTarget | null` and
scalar/UTF-16 conversion helpers. DTOs follow shared contracts above.

- [ ] Write failing fixture-driven tests: canonical bytes/hash agree across languages;
  code whitespace survives; annotation text enters search text; script/event/style and
  remote/data-SVG image input is rejected; duplicate IDs, unpaired surrogate, over-depth,
  over-node-count and either size limit fail without changing the original object.
  For `"A😀é B"`, a scalar range selects exactly the intended quote after a round trip.
- [ ] Run `uv run pytest tests/test_notebook_documents.py -q` and
  `npm --prefix web test -- --run src/features/notebooks/__tests__/document.test.ts`;
  verify failure is due to the missing notebook implementation.
- [ ] Implement pure validators, hash/text/render helpers and schema DTOs. Escape literal
  text, derive fixed palette/semantic classes and extend the existing preview allowlist
  only for these classes. Preserve safe existing engine/legacy previews. Unknown schema
  reads are classified read-only; writes reject them. No editor dependencies in this task.
- [ ] Run the same tests plus `uv run pytest tests/test_library.py -q` and existing reader
  frontend tests; verify prior safe-reader content still displays.
- [ ] Commit only Task 1 files: `feat: define canonical notebook documents`.

## Task 2: Atomic Library commits and notebook registration

**Files:** Create `src/assistant/notebooks/{schema,service}.py`,
`tests/test_notebook_storage.py`. Modify `src/assistant/{core/migrations,library/models,library/service,lifecycle/tables}.py`.

**Interfaces:** Produce `NotebookService(db, clock, library)`,
`register(ctx, workspace_id, command: RegisterNotebook) -> dict`,
`get(ctx, page_id, revision: str | None = None) -> PageState`,
`commit(ctx, workspace_id, page_id, command: Commit) -> PageState`, and
`commit_in(conn, ctx, workspace_id, page_id, staged, request_id) -> PageState`.
Produce `PreparedNotebookDocument` from Task 1 validation/rendering; add
`LibraryService.prepare_notebook(operation, document) -> StagedOperation` with typed
notebook data. `apply_in` consumes that staged data in its existing transaction.
Also produce `LibraryService.prepare_notebook_rename(ctx, operation: Rename) -> StagedOperation`:
it snapshots the current canonical document and stages its changed title with the
expected note revision. Public `apply` uses it for notebook page renames; `_Change.rename`
commits the canonical title/HTML/new note revision atomically. An unprepared notebook
rename through `apply_in` is refused. Folder and legacy-note renames keep their behavior.
Checkpoint rows are seeded by test fixtures until Task 3 produces their service.
Outer notebook mutations own the caller's request ID. Produce
`derived_request_id(request_id: str, step: str) -> str` as the SHA-256 hex digest of
`notebook-library:{request_id}:{step}` for nested Library receipts; use distinct `root`,
`note` and `rename` steps. This avoids reusing the outer ID for a different operation
payload while retaining atomic receipts and bounded ID length.

- [ ] Write failing tests for fresh migration/idempotent migration; create/edit and replay;
  a forced exception after revision insertion rolls back HTML, canonical row, current
  pointer, chunks and receipt. The same request ID with a changed document conflicts.
  Direct raw edit of a notebook page fails, while legacy raw edit still works.
  A Library rename of a notebook page updates its canonical title and immutable revision;
  a racing content save cannot commit an old title/body over a newer revision.
  Cross-owner/workspace IDs, nested notebook roots and a root move creating overlap fail.
- [ ] Run `uv run pytest tests/test_notebook_storage.py -q`; confirm expected failures.
- [ ] Implement migration 1460 and classify all seven new tables in lifecycle exports.
  Keep blob writes outside transactions; insert canonical sidecars inside
  `_Change.add_revision` for staged notebook operations. Require typed validated notebook
  data for every content revision of a registered page. Retain owner-only rules and use
  `apply_once` with document hash in the outer operation identity, not merely derived HTML.
  Validate root non-overlap in existing Library move operations as well as registration.
  Never nest `db.write()`; reuse `LibraryService.apply_in`.
- [ ] Implement first commit with client note ID, collision-safe title and lazy Unfiled
  folder/registration in the same transaction. A no-content draft creates nothing.
  Content-only saves use the note revision, without depending on an unrelated tree change;
  structural create/title/location changes retain appropriate tree checks. Dedupe unchanged
  document commits. Library read DTOs add optional `representation: "notebook"|"legacy"`.
  Validate attached source references against scope, and assistant-origin IDs against
  stored acceptance events; a normal client save cannot fabricate assistant provenance.
  Checkpoints based on the pre-rename revision enter the normal conflict flow and keep
  local text rather than silently overwriting the canonical rename.
- [ ] Run `uv run pytest tests/test_notebook_storage.py tests/test_library.py tests/test_library_recovery.py tests/test_data_lifecycle.py -q`.
- [ ] Commit Task 2: `feat: persist notebook pages with atomic library revisions`.

## Task 3: Conditional draft checkpoints, routes and typed clients

**Files:** Create `src/assistant/notebooks/{drafts,routes}.py`,
`tests/test_notebook_drafts.py`, `tests/test_notebook_routes.py`,
`web/src/api/{notebooks,fakeNotebooks}.ts`, `web/src/api/notebooks.test.ts`.
Modify `src/assistant/app.py`, `web/src/api/{contracts,fake}.ts`.

**Interfaces:** Produce `NotebookDrafts(db, clock, library)`,
`get(ctx, workspace_id, page_id) -> PageState`,
`checkpoint(ctx, workspace_id, page_id, command: Checkpoint) -> PageState`, and
`list(ctx, workspace_id) -> list[dict]`. Expose Task 2 services and the first seven API
routes in the contract table. Frontend produces `getNotebookPage`, `listNotebooks`,
`listNotebookDrafts`, `registerNotebook`, `checkpointNotebook`, `commitNotebook`, plus
`notebookWrite<T>(method, path, body): Promise<T>` using `{replay:false}`.

- [ ] Write failing tests for CAS revision 0 creation, same-payload exact replay, changed-ID
  conflict, simultaneous writers, a late commit of a pinned older checkpoint, restart
  with a newer host checkpoint than committed revision, trashed ancestry and wrong scope.
  A checkpoint/save failure leaves prior host state intact. Read/list routes make no jobs.
- [ ] Run `uv run pytest tests/test_notebook_drafts.py tests/test_notebook_routes.py -q`
  and `npm --prefix web test -- --run src/api/notebooks.test.ts`; inspect expected failures.
- [ ] Implement immutable checkpoint records and conditional active-draft advancement.
  Existing page checkpoints recheck committed-note revision; a second writer cannot base
  a new checkpoint on an obsolete server draft. An exact replay retrieves its receipt
  before stale checks. Task 2 commit atomically pins/commits the requested checkpoint
  without clearing a newer host draft. Add a commit receipt lookup through the same
  command replay, not a newly generated request ID.
- [ ] Add authenticated routes, app service wiring and matching realistic fake responses.
  Validate params and body scopes centrally. Ensure drafts belonging to an uncommitted
  page do not require a Library read to recover. Preserve the normalized title/document
  returned by the first commit; it cannot masquerade as an ordinary concurrent edit.
- [ ] Run the same tests plus `npm --prefix web run typecheck`; compare fake/real DTOs in
  `web/src/api/notebooks.test.ts`, including read-only unknown-schema data.
- [ ] Commit Task 3: `feat: checkpoint notebook drafts with recoverable request identities`.

## Task 4: Rich writing, annotations and local recovery

**Files:** Create `web/src/features/notebooks/{NotebookPage,NotebookEditor,NotebookToolbar,NotebookAnnotations}.tsx`,
`{editorSchema,clipboard,localDrafts,useNotebookDraft}.ts`, `notebooks.css`,
`__tests__/{NotebookEditor,NotebookRecovery,NotebookAnnotations}.test.tsx` and root `DESIGN.md`.
Modify `web/package.json`, `web/package-lock.json` only for the agreed community editor.

**Interfaces:** Produce `NotebookPage({workspaceId,pageId,parentId,onCommitted})`,
`NotebookEditor({document,onTransaction,readOnly,onSelectionChange})`,
`useNotebookDraft(scope, api) -> {document, status, update, flush, commit, resolveConflict}`,
`readLocalDraft(scope)`, `writeLocalDraft(scope,envelope)`, `clearLocalDraft(scope,hash)`.
`scope` contains owner/workspace/page/device plus a tab-local branch ID. The recovery
envelope includes local edit generation, server bases, exact pending commands and hashes.
Statuses use the seven design labels; storage failure has an explicit copy/export path.

- [ ] Before product code, complete the visual preparation described above. Read current
  editor package docs, resolve compatible exact versions, then install only those packages.
  Record dependency/licensing decisions and the writing/focus/review states in DESIGN.md.
- [ ] Write failing tests with fake timers and deferred network responses: local write by
  300 ms; host save after 750 ms idle or 5 seconds continuous typing; dirty commit at
  30 seconds; late checkpoint/commit ACK cannot replace or clear a later generation;
  same-device tabs keep different local branches; storage quota/offline/rejected auth
  leaves text recoverable; refresh replays the pending exact command before new writes.
- [ ] Run `npm --prefix web test -- --run src/features/notebooks/__tests__/NotebookRecovery.test.tsx`.
  Write/run editor tests showing paste/undo preserves indented code and IME composition,
  block IDs stay stable on ordinary edits, duplicates pasted within the page get new IDs,
  and deleting an annotated block requires remove/detach choice. Observe missing failures.
- [ ] Implement Tiptap extensions and the pure document bridge, toolbar/shortcuts and
  semantic study nodes. Only explicit palette tokens and safe links/images survive paste.
  Reject oversized insertion as one transaction; report unsupported parts and preserve
  textual fallback. Offer Plain text paste and alt text. Import no scripts or remote
  image resources. Map annotation ranges through editor transactions; when an exact
  anchor can no longer be maintained, preserve its quoted context as a visibly detached
  annotation. Keep editor instance stable across saves/panel changes; suppress
  save/apply during unfinished composition. Avoid rerendering the complete app per key.
- [ ] Implement local/host save scheduling and generation-aware acknowledgements using
  Task 3 clients. Commit/recovery serializes per page while allowing typing; flush on
  internal navigation, with local fallback when disconnected. A conflicted branch offers
  compare, create a distinct page, or explicit replace against a selected latest base.
  Unknown schema is read-only with raw JSON and HTML access. Do not retrofit all older
  app drafts onto this new store.
- [ ] Run `npm --prefix web test -- --run NotebookEditor NotebookRecovery NotebookAnnotations`
  and `npm --prefix web run typecheck`. Use a real browser editor smoke check
  for IME, selection, paste and history because jsdom cannot certify ProseMirror behavior.
- [ ] Commit Task 4: `feat: add rich notebook writing and draft recovery`.

## Task 5: Navigation, source capture and legacy compatibility

**Files:** Create `src/assistant/notebooks/conversion.py`,
`tests/test_notebook_conversion.py`, `tests/test_notebook_compatibility.py`,
`web/src/features/notebooks/{NotebookView,NotebookNavigation,NotebookSources}.tsx`,
`__tests__/{NotebookNavigation,NotebookSources,NotebookCompatibility}.test.tsx`.
Modify notebook service/routes, `library/review.py`, `web/src/router.ts`,
`router.test.ts`, `api/contracts.ts`, `features/library/LibraryStudio.tsx`,
`features/review/ReviewPanel.tsx`, `features/workspaces/WorkspaceShell.tsx`.

**Interfaces:** Produce `preview_conversion(ctx,note_id,revision) -> ConversionPreview`,
`NotebookService.convert(ctx,workspace_id,command: Convert) -> PageState`,
`NotebookService.restore(ctx,page_id,command: Restore) -> PageState` and their routes.
`ConversionPreview` returns proposed document, original pinned reference and explicit
warnings; convert re-runs the same deterministic conversion against that pinned revision.
Frontend adds route `{area:"notebooks",pageId:string|null}` and paths
`notebooks`, `notebookPage(id)`. Source controls use existing material search/ingestion
and public-URL import clients, then attach the resulting scoped revision/location.

- [ ] Write failing backend/frontend tests for populated root registration; moving a
  legacy note into a root; clear Library note/Study guide/Notebook page labels; conversion
  creates a new copy and preserves unsupported original HTML; unknown/stale source revision
  conversion fails safely. Legacy review still works, while notebook request/accept is
  refused before enqueue or mutation, including direct endpoint calls.
- [ ] Run `uv run pytest tests/test_notebook_conversion.py tests/test_notebook_compatibility.py -q`
  and the three Task 5 frontend tests; verify expected failures.
- [ ] Implement typed notebook tree/recent/draft views through Library IDs and search.
  Reuse existing folder mutations rather than a second hierarchy. Add explicit conversion
  preview/copy and history restore as a new canonical revision with draft CAS. Historical
  assessments remain readable but their polished HTML cannot be accepted for notebooks.
- [ ] Add Notebook under Learning, preserve Notes and Write destinations, and route
  Library notebook editing to the rich page. Add focus state for notebook page IDs in
  WorkspaceShell without triggering new native focus behavior. Preserve caret/scroll
  when toggling focus; lazy-load editor code through DeferredPanel.
- [ ] Add source attachment/removal, manual reference labels and quoted source capture.
  Ordinary paste never ingests a source; explicit Attach quotation imports text through
  existing ingestion and stores the returned exact reference. Existing URL import retains
  its receipts; a pasted URL alone does not fetch. Deleted/inaccessible sources display
  unavailable status without deleting owner writing or losing the attached label.
- [ ] Run Task 5 tests, router tests, existing Library/Review tests and typecheck. Verify
  keyboard navigation and small-screen panel behavior in the browser.
- [ ] Commit Task 5: `feat: organize notebooks and preserve legacy note workflows`.

## Task 6: Bounded, source-aware assistance jobs

**Files:** Create `src/assistant/notebooks/{assistance,assistance_schema,jobs,patches}.py`,
`src/assistant/agent/prompts/notebook_assist.md`,
`tests/test_notebook_assistance.py`, `tests/test_notebook_assistance_sources.py`.
Modify notebook routes/app wiring, `src/assistant/features.py`, `agent/policies.py` and
frontend notebook API/types/fake.

**Interfaces:** Produce `NotebookAssistance(db,clock,library,jobs)`,
`estimate(ctx,page_id,command) -> AssistanceEstimate`,
`request(ctx,page_id,command: Assist) -> Job`,
`get(ctx,assistance_id) -> AssistanceResult`, `list(ctx,page_id) -> list[AssistanceResult]`.
Register job kind `notebook_assist` in both app and standalone worker feature imports.
Add policy `notebook_assist` at conversation tier, `personal=False`, 6,000 output tokens.
Snapshot at most 40,000 selected/page text characters, six source excerpts of at most
4,000 characters each, and a 1,000-character instruction. Reject oversized requested
scope before dispatch and offer narrower selection; display exact source coverage.

Output contains summary, coverage, findings and at most 20 independent patches.
Each `NotebookPatch` has ID, kind (`replace_text`, `replace_blocks`, `insert_after`,
`reorder`), target block IDs, before hash, nullable scalar range/quote, replacement
content/order, explanation, `code_change` and supplied source references. Strict per-kind
validation rejects unused/invalid fields. Model-supplied origins, IDs and citation claims
are untrusted; the server assigns new node IDs and provenance after validation.
Findings distinguish `supported`, `mismatch`, `not_in_supplied_material`, `unverified`.
Check permits no-source no dispatch; Expand may return explicitly unverified explanations.

- [ ] Write failing scripted-model tests: no dispatch until explicit request; exact replay
  creates one job; selection/page scope enforcement; no-source Check fails before queue;
  bounds return visible coverage; model-supplied citations cannot exceed provided excerpts.
  Wrong-source workspace, source deletion during generation, moved/trashed page and
  invalid patch schema cannot publish actionable results. Assert attempts, memory and
  recall proposal counts are unchanged across all four actions.
- [ ] Run `uv run pytest tests/test_notebook_assistance.py tests/test_notebook_assistance_sources.py -q`.
  Include disabled model, exhausted budget, cancellation before dispatch and response-loss
  after dispatch; verify the existing reconciliation behavior rather than inventing a retry.
- [ ] Implement pure patch checks in `patches.py`: quote/range/hash match, allowed nodes,
  scalar offsets, code-change flag, source allowlist and overlap detection. The proposed
  replacement must pass Task 1 document/render limits. Clean up cannot silently alter a
  code block; Organize surfaces removed/merged text; unverified Expand has no fake citation.
- [ ] Implement estimate/request/job/result persistence using structured policies,
  BudgetService and `runtime.mark_dispatch`. Queue plus assistance snapshot row must be
  atomic: use existing `queue_in` within the request transaction, not nested JobService
  enqueue. Stale page edits do not throw away finished reviewable results; record them
  as stale. Source/page availability is rechecked inside publication. Failed/cancelled
  jobs and confirmed identities remain listable; no worker writes the owner's page.
- [ ] Wire policy checks and feature imports; no personal profile/history retrieval,
  general web research or secondary agent loop. Demo returns an explicit no-model result,
  not pretend corrections. Reuse standard job status/cancel API and accounting rules.
- [ ] Run Task 6 tests plus `tests/test_notebook_routes.py` and existing notes-workspace
  tests; verify module imports register the new handler in standalone worker execution.
- [ ] Commit Task 6: `feat: propose scoped notebook improvements with source evidence`.

## Task 7: Atomic acceptance and understandable suggestion review

**Files:** Extend `notebooks/{patches,assistance,routes}.py`; create
`tests/test_notebook_patch_acceptance.py`,
`web/src/features/notebooks/NotebookAssistance.tsx`,
`__tests__/{NotebookAssistance,NotebookSuggestionRecovery}.test.tsx`.
Extend frontend API/types/fake and `NotebookPage.tsx`.

**Interfaces:** Produce `apply_patch_set(base, patches, selected_ids) -> NotebookDocument`
and `NotebookAssistance.decide(ctx,assistance_id,command: Decide) -> DecisionResult`.
`DecisionResult` includes assistance revision/accepted/dismissed IDs and PageState for
acceptance. Inputs pin committed note revision, current draft revision/hash and result
revision. Dismissal changes only result metadata. A residual result is computed from the
original snapshot plus precisely the recorded accepted patches, never a string search
over today's text. Overlapping patches cannot both be accepted; mark the remainder
unavailable and disable Accept all rather than silently choosing an order.

- [ ] Write failing tests for two nonoverlapping accepts, individual dismissal, Accept all,
  conflicting/duplicate IDs, different patch ordering, typed edits and altered draft state,
  source deletion, two concurrent decisions, and replay after lost acceptance response.
  `"same 😀 quote ... same 😀 quote"` changes only the target occurrence. A deliberate
  failure between page revision and acceptance metadata rolls back both.
  Replacing an annotated block preserves/detaches its annotations visibly; it cannot
  silently delete them or erase accepted/source origin metadata.
- [ ] Run `uv run pytest tests/test_notebook_patch_acceptance.py -q` and write/run frontend
  tests showing no editor change before acceptance, before/after and deletion visibility,
  stale disabling after local typing, and retained command identity after rejected replay.
- [ ] Implement acceptance in one transaction: validate result/draft/note/source state,
  construct/validate canonical output, use typed Library staging, record acceptance event,
  update current checkpoint and residual state. Stage blobs before the transaction but
  recheck all comparisons inside it. Assistant-origin additions and owner acceptance
  remain distinguishable. A replay returns the same revision, not another acceptance.
- [ ] Implement action/explicit scope controls, estimates, status/cancel, review panel,
  independent accept/dismiss and copy-only stale results. Keep editor available while
  jobs run and preserve selection when opening the panel. Require a short explicit action
  to retry paid work; polling or reconnecting cannot create a new request ID.
- [ ] Apply an accepted output as one undoable editor transaction without resetting the
  editor instance. Undo is an ordinary owner document change saved as a new revision;
  acceptance events remain intact and remaining suggestions become stale. A late accept
  ACK received after newer local typing cannot install the older document over that text.
- [ ] Run Task 7 backend/frontend tests, Task 4 recovery tests and typecheck. Exercise
  accept → type → undo → refresh in a real browser using scripted suggestions.
- [ ] Commit Task 7: `feat: review and accept notebook suggestions without losing edits`.

## Task 8: Clean/handwritten presentation and export

**Files:** Create `src/assistant/notebooks/presentation.py`, `assets/` files listed above,
`tests/test_notebook_presentation.py`,
`web/src/features/notebooks/NotebookPresentation.tsx`,
`__tests__/NotebookPresentation.test.tsx`. Extend notebook routes/CSS and shared preview
styles; update Python build packaging only if needed to include fixed font assets.

**Interfaces:** Produce `present(document,style: Literal["clean","handwritten"], *,standalone: bool) -> str`,
`font_asset(name: str) -> bytes` for an exact allowlist of font names, and
`export_pdf(ctx,page_id,revision,style) -> bytes` using the existing local PDF printer.
Add presentation/export/PDF and fixed-font routes. Preview keeps the existing inert
reader sandbox; standalone HTML embeds @font-face data and license attribution.

- [ ] Write failing tests comparing extracted words/code/source labels for both styles;
  font bytes and license are local, code is monospace and no external URL is fetched.
  Unknown styles/asset paths fail; unknown schema exports raw canonical data plus the safe
  saved projection rather than a lossy rewrite. Missing printer returns pdf_unavailable.
- [ ] Run `uv run pytest tests/test_notebook_presentation.py -q` and the matching frontend test.
- [ ] Bundle pinned font assets/license/checksums and implement application-owned style
  rendering. Presentation GET/export only read saved revisions and never invoke a model.
  Client export first flushes/commits the requested draft, then uses the acknowledged
  exact revision. Switching style alone does not create a content revision or dirty draft.
  Keep UI font assets same-origin; self-contained export embeds them without weakening
  the existing reader's font/network CSP for unrelated notes. Notebook preview embeds
  font bytes under its own `font-src data:` inert policy; it needs no font network access.
- [ ] Add print CSS: expand collapsed content, preserve annotation/provenance labels,
  repeat table headers where supported and prevent clipped wide images/code. Screen
  code scrolls; print wraps/continues visually without changing copyable source text.
  Label Browser Print → Save as PDF fallback and offer direct PDF only when available.
- [ ] Run the tests and browser-print a long fixture in both styles, inspecting all pages.
  Check font loading, Unicode fallback, tables, code, selectable text and no clipped last
  lines. Use existing PDF tooling if available at execution time; retain sample artifacts
  outside the repository. A raster-only image is not an acceptable notebook export.
- [ ] Commit Task 8: `feat: export editable study notes with handwritten presentation`.

## Task 9: Backup, deletion and source-availability integration

**Files:** Create `src/assistant/notebooks/lifecycle.py`, `tests/test_notebook_lifecycle.py`.
Modify `lifecycle/{tables,deletion,maintenance}.py`, `sources/service.py`,
`notebooks/{service,assistance,jobs}.py` and local recovery cleanup/session integration
only as needed. Extend `tests/test_data_lifecycle.py` where the global registry is tested.

**Interfaces:** Produce `source_refs_available(conn,ctx,workspace_id,manifest) -> bool`,
`invalidate_source_results_in(conn,ctx,source_id) -> None`,
`erase_notebook_local_state(scope) -> void` in the frontend local store. Register new
tables/digest references with existing lifecycle discovery; use ordinary note/workspace
foreign keys for erasure. Do not add a cascade from source references to owner notes.

- [ ] Write failing tests: backup/restore round-trips canonical documents, checkpoint-only
  drafts, inline images, notebook roots, accepted origins and completed assistance after
  queue omission from owner export. Export archive includes every referenced blob and
  all seven tables; the registry reports no unclassified tables.
  Workspace/page erasure removes their new data and receipts according to existing rules;
  source removal preserves owner writing but invalidates affected assistance use.
- [ ] Run `uv run pytest tests/test_notebook_lifecycle.py tests/test_data_lifecycle.py -q`.
- [ ] Integrate availability checks at source soft-delete, hard erasure, result read,
  publication and acceptance. Opaque source pointers in notebook text do not imply access.
  Do not persist separate raw source excerpt caches in assistance results. Scrub or hide
  unavailable derived results and job/source snapshots through existing deletion hooks;
  keep an informative non-sensitive unavailable receipt so recovery does not redispatch.
- [ ] Verify snapshot/result/checkpoint blob columns participate in backup and orphan
  sweep. Do not claim owner JSON exports can be imported: the existing restore path is
  backup restore. Test JSON export completeness separately from a real backup round-trip.
  Extend startup integrity checks to detect missing canonical blobs or sidecar rows for
  notebook revisions; open affected notes read-only with recovery/export access.
- [ ] Clear corresponding local branches/pending commands on confirmed page/workspace
  erasure and prevent resurrection after reconnect. Sign-out hides owner-scoped drafts
  from other sessions without silently deleting that owner's recoverable writing.
  Record surviving local data on a disconnected device as a practical erasure limit.
- [ ] Run Task 9 tests, all notebook backend tests and recovery frontend tests.
- [ ] Commit Task 9: `feat: preserve notebook ownership through backup and deletion`.

## Task 10: End-to-end verification and release evidence

**Files:** Create `docs/release/2026-11-14-study-notebook.md`; update `README.md` and
`docs/operations/setup.md` with actual shipped behavior. Add focused regression tests to
owning test files only for newly discovered failures. Do not describe follow-ons as shipped.

**Interfaces:** Consumes the completed first-release workflow from Tasks 1–9. Produces
mechanical evidence, inspected visual samples, known limits and an independent whole-change
review before marking the feature delivered. No new product API belongs in this task.

- [ ] Run `uv run pytest tests/test_notebook_*.py -q` and
  `npm --prefix web test -- --run src/features/notebooks src/api/notebooks.test.ts --maxWorkers=2`.
  Resolve failures before broadening checks; capture failing regressions for actual defects.
- [ ] Run `uv run pytest -q`,
  `npm --prefix web test -- --run --maxWorkers=2`,
  `npm --prefix web run build`, Ruff on changed Python files and `git diff --check`.
  Run full backend/frontend suites sequentially to avoid the existing concurrency-related
  test timeouts. Report unrelated baseline failures distinctly with evidence.
- [ ] Start an isolated disposable demo backend and use the available browser workflow.
  Complete: new rough page → rich paste → checkpoint/restart → organize → reviewed change
  → undo → history restore → move/search → both presentations → export/print → trash/restore.
  Test two tabs, offline/reconnect, unavailable storage and late responses. Inspect desktop
  1440×1000 and narrow 390×844, light/dark, 200% zoom and keyboard-only navigation.
- [ ] Verify legacy Notes article generation, Letters scratchpad, Library raw editing,
  generated-note reading/export and legacy assessment still work. Confirm absent OCR/
  flashcard controls do not promise unfinished features. Inspect browser warnings/errors
  and generated editor bundle loading; document material performance regressions.
- [ ] Arrange the required independent whole-change review using the owner's selected
  execution workflow. Reconcile material findings and rerun only relevant checks after
  fixes, then the final required build/checks when code changes warrant them.
- [ ] Record actual checks, screenshots/artifacts, dependencies/font provenance and
  checkpoint retention tradeoff. Scripted models establish mechanics only. Offer a small
  live-quality evaluation only after the owner supplies a spending cap; do not start one
  as part of mechanical verification or block offline writing on it.
- [ ] Commit Task 10: `docs: record study notebook delivery and validation`.

## Spec coverage and plan review

| Approved requirement | Owning tasks |
| --- | --- |
| Typing, formatting, code, tables, images and semantic study blocks | 1, 4 |
| Organization, search, recent pages, drafts and stable links | 2, 3, 5 |
| Focus, keyboard use, accessibility and responsive states | 4, 5, 10 |
| Annotations, source quotations and assistant provenance | 1, 4, 5, 7 |
| Local/host recovery, conflicts and exact operation replay | 2, 3, 4, 7 |
| Four explicit assistance actions, bounded evidence and budgets | 6, 7 |
| Independent acceptance, stale results, undo and revision restore | 5, 7 |
| Clean/handwritten presentation, selectable HTML and print/PDF | 8 |
| Legacy conversion, blocked raw edits and assessment compatibility | 2, 5 |
| Source deletion, privacy, backup/restore and orphan blobs | 6, 7, 9 |
| First-release validation and limits of demo/live evidence | 10 |

Self-review: each first-release design requirement maps to a task; the five Review Focus
conditions have specific regression cases above. DTOs, document hashes, scalar ranges,
canonical sidecars, pinned checkpoints and decision revisions are shared contracts.
Package patch versions and font commit hashes are resolved/pinned at implementation
time, rather than invented in this plan. No follow-on OCR/recall/guide task is hidden in
the writing release. The independently reviewed design's two compatibility corrections
are implemented explicitly by Tasks 2 and 5.

Owner review of this plan and choice of native or subagent-driven execution precedes
implementation. Native is recommended because transaction/recovery changes and editor
acceptance share state across most tasks; one implementer can keep those contracts
consistent, followed by independent whole-change review.
