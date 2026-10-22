# Personal Assistant — Product and Architecture Specification

Date: 2026-10-22. Status: formal review draft. Concept direction is approved; the written architecture and execution plan await the user's independent review. No product code is implemented.

Companion documents: [roadmap](../../roadmap.md), [V1 implementation plan](../plans/2026-10-22-v1-implementation.md), [review brief](../../review/2026-10-22-review-brief.md).

## 1. Purpose and success

Create a personal assistant that helps its owner understand material, practise useful skills, choose achievable next actions, and improve over time. It contributes explanations and research beyond supplied sources. It remembers what was attempted and what helped, and creates durable HTML notes that can be studied again.

The core loop is: discuss → understand → attempt → observe → improve notes and next actions → revisit. The product's value comes from continuity between these steps. A generated note is not evidence that the owner mastered its contents; a completed task is not automatically an independently demonstrated skill.

Primary user: the owner of this project. V1 is a single-owner application with authenticated laptop and phone access to the same backend. Local-only operation remains available. Public signup, teams, arbitrary autonomous desktop access, email sending, and phone calls are excluded.

V1 succeeds when the owner can bring multiple sources, ask a concise question, inspect cited sections, save a useful HTML note, receive a realistic commission, submit an attempt, and resume the work after closing the browser. Progress must survive process restart and must not depend on the original Chatty or Web Notes servers running.

## 2. Product roles and initiative

Tutor and Coach are active in V1. Interviewer is V3. Thinking Partner and Workshop Partner become structured activities in V2. They share the owner's records, with relevant context selected per workspace; they do not require separate copies of personal history or separate concurrent agents.

Delivery preferences are independent axes: warmth, directness, initiative, and detail. V1 settings are `directness=gentle|direct|blunt`, `initiative=on_request|within_goals`, `detail=brief|balanced|deep`, and `language=english|hinglish`. Defaults are direct, within_goals, brief, and english. Settings can be changed in the app without deleting history.

The assistant may challenge a specific choice using evidence from the conversation, admit that its plan was unrealistic, or propose a smaller task. It must distinguish observation from inference. It does not invent personal history, attribute a permanent flaw to one attempt, or use escalating hostility to force engagement. Motivation and encouragement belong within coaching rather than a separate bot.

Within an active goal and the configured spending limit, V1 may prepare internal draft notes, propose commissions, retrieve sources, and conduct bounded research. A clearly expressed commitment can become an active task. An ambiguous idea remains a suggestion. Marking work done, overwriting user-written material, dropping an accepted commitment, and changing a goal require an explicit user action or an unambiguous request in the current conversation. External publication has no V1 tool.

## 3. Version-one scope

### 3.1 Learning and conversation

- Workspaces group a subject or goal. Each has multiple threads, active material, and a concise session bookmark. Switching Tutor/Coach preserves the thread and relevant evidence.
- Stream replies with explicit accepted, text, tool-activity, completed, stopped, and error events. A second turn does not silently replay a disconnected request. Stop retains received content and accounts for already incurred calls.
- Teach briefly by default; deepen on request or demonstrated need. Provide a hint, example, or full answer according to the request. Do not force a quiz after every answer.
- Sources may support an answer, disagree, or omit relevant information. The assistant can contribute general knowledge; claims described as verified require retrieved evidence. Relevant version and assumption differences must be considered before calling a source wrong.
- Cite a document revision and page/section location. Every displayed citation must resolve to a stored source location. A model-produced identifier that does not resolve is rejected or shown as an unavailable reference, never converted into a fabricated link.

### 3.2 Internal notes library

- Nested folders and note pages; create, move, rename, reorder, trash, restore, and revision history. Stable note IDs determine links, so moving or renaming a note does not break its URL.
- Standard study pages use a shared template for concise prose, code, comparisons, examples, and optional practice. Custom HTML documents are supported as artifacts; executable custom interactivity is V2.
- V1's safe reader uses the application's shared reading stylesheet and sanitized semantic content. It preserves the original document for download, but does not execute or embed arbitrary source CSS/JavaScript. More faithful isolated custom styling and interactivity are V2; AI-authored standard HTML pages can still be complete, styled standalone exports.
- A published-in-app note is privately readable in the assistant library. This is different from an externally published website.
- Preserve source HTML separately from extracted text and safe presentation. V1 custom HTML preview disables scripts, forms, embedded frames, external resource loading, and navigation that escapes the viewer. The app renders generated content in a sandboxed, unprivileged document with a restrictive content policy, never as application markup. Source HTML can be downloaded by the owner; it is not served as an executable same-origin page.
- Standard page generation reuses styling rather than asking a model to recreate the app shell. Display source references and supplementary explanations where useful.
- Edits require an expected revision and a request ID. Stale writes return a conflict with the current revision. Retrying the same request ID and same payload returns the original result; reuse with a different payload is a conflict.

Library mutations compare `expected_revision` against the workspace library-tree revision. A note-content edit additionally supplies `expected_note_revision` against the current immutable note revision. Mutation results return `library_revision` and `note_revision` separately. Both checks and the operation receipt occur in one metadata transaction.

### 3.3 Sources and retrieval

- V1 accepts pasted text and uploaded HTML/text/PDF. PDF support starts with digital text; optional OCR is V2. Upload failures explain the limitation and preserve the rest of the library.
- Import selected Web Notes library content read-only using an explicit server-side directory configured by the operator. Users and models cannot submit arbitrary server paths. Import uses the canonical catalog/content, never history, trash, or generated duplicates. The adapter must not write the original repositories.
- Public-page fetch/search is supported through a configured provider and queued ingestion. Browser-authenticated pages and subscription-content capture are V4.
- Chunk HTML by headings while preserving code, tables, lists, and source anchors. Store original revision, extraction version, content hash, and chunk locations. A changed source replaces only that source's active chunks. Other documents remain searchable.
- Start with SQLite FTS5 search plus exact title/ID matches. Optional local embeddings can be enabled in V2 after measuring retrieval gaps; do not make hosted embeddings, a cross-encoder, or query rewriting mandatory for V1. The retrieval API leaves room for hybrid ranking.
- Old revision references remain readable until explicitly deleted. Default retrieval searches current, non-trashed sources only. Deleted or forbidden material is filtered before prompt construction.

### 3.4 Goals, commissions, and attempts

- Store goals, suggestions, commitments, and unresolved questions as different kinds of action record. Every assistant-created action records its origin and reason.
- A daily commission has a goal, reason, effort estimate, finish condition, relevant material links, and an optional smaller version. Default proposal: one primary commission, one short review, and one optional stretch. This is a maximum of three suggested items, not a quota to fill.
- The user supplies available minutes; do not infer fitness, fatigue, or time availability from laptop activity. A proposal's estimated effort must fit that declared budget. A light day may contain one small item or no new work.
- Today can prepare the day's proposal once the owner supplies available minutes or has explicitly saved a daily availability preference. Opening the view does not create repeated paid generations. V1 has no scheduled reminder or recurring preparation service; those require V2's explicit proactivity settings.
- Existing accepted commitments are considered before new proposals. Generation uses a unique `(owner, local_date, plan_revision)` request key and never duplicates tasks after refresh. A changed daily plan creates a visible revision; it does not silently replace accepted work.
- Action states are suggested, accepted, in_progress, completed, deferred, and dropped. Deferral has an explicit date or no scheduled date. Do not automatically accumulate missed work as overdue debt.
- Attempts record the prompt/task, submitted answer or artifact, hints used, feedback, evidence type, and source revision. Evidence types are self_report, artifact_submitted, rubric_reviewed, and execution_checked. Only a real execution result can support execution_checked.
- Basic V1 practice targets an observed difficulty with one repair exercise. Rich spaced/varied transfer practice and misconception-pattern analysis are V2. Store enough provenance now to support them later.

### 3.5 Continuity, memory, and control

- A bookmark contains resolved points, current difficulty, active source/note references, and the next step. Show a short re-entry brief when returning to a workspace. Persist bookmarks explicitly or at a useful session boundary, not through a mandatory extra model call on every message.
- Keep owner preferences/goals, thread continuity, learning evidence, and source knowledge separate. Inferences have supporting references and can be corrected or removed. No mandatory knowledge-graph database is needed: explicit relationship rows are sufficient.
- Sessions and accepted tasks do not inherit Chatty's fading transcript policy. V1 keeps them until the owner deletes them. Optional memory can be edited, disabled, or forgotten.
- V1 export contains owner-readable JSON metadata and source/note files. Restore is operator-controlled, validates schema and content hashes, and creates a backup before replacement.
- Deleting a source removes its active retrieval entries and invalidates dependent summaries. Derived records retain an unavailable-reference marker where needed. Forgetting personal material additionally invalidates derived personal memory and bookmarks and offers deletion of referenced messages/notes; generated copies in owner-edited notes are listed so the operation is not falsely described as erasing all copies. Minimal financial ledger metadata has no prompt text. Exported files and operator backups require separate deletion.

## 4. Architecture decisions

### ADR-01: One Python backend and one React client

Use Python 3.12+, FastAPI, Pydantic, SQLite, and the selected Chatty provider infrastructure. Use React 18.3.1, TypeScript 5.6.3, and Vite from the Chatty client as the initial frontend baseline. Retain baseline lockfiles and verify the compatible Node runtime before installation. Node is needed for the frontend build, not a second production backend.

Adapt Web Notes' small catalog and file-operation contracts into Python and use its existing tests as behavioral references. This supersedes the exploratory Node-worker proposal. It avoids maintaining a Python database and a separate mutable filesystem catalog, and avoids a second process/protocol for basic library writes. Preserve the useful behaviors and provenance; do not mechanically transplant Next/React 19 components into React 18.

### ADR-02: Selective reuse in an independent application

Source-inspection baselines:

| Source | Commit | Reuse boundary |
| --- | --- | --- |
| Chatty | `d1bc5078d2f48ddd24c6a3a3304cec5f8f448456` | Provider, pricing/usage, streaming/client primitives; new assistant host |
| Learning Assistant | `56b11d7157f612693fea7abcae5bd91a566026df` | Extraction/metadata and retrieval ideas; adapt, not its single-upload index lifecycle |
| Notes root | `fc13ccf2808ab720f4d5d313733800b84a24af3e` | Canonical content and metadata conventions; selected read-only imports |
| Notes web | `a9ec3994e365792c6e02b53af3a7897089b5caac` | Library behaviors, existing test cases, HTML extraction approach |

Chatty and Learning Assistant were clean during inspection. Notes root and web have staged content changes; commit IDs do not describe those working trees completely. The implementation import must record selected file hashes, distinguish tracked code from personal content, and preserve original checkouts. Copy no `.git`, credentials, runtime databases, transcripts, embeddings, dependency trees, generated content, or archived worktrees. Preserve applicable source notices. Git initialization and code import happen only after plan review.

Keep the imported `src/chatty` namespace initially as a private compatibility base to avoid unrelated renaming. New application code lives in `src/assistant`; the new entry point mounts only assistant routes and jobs. Do not launch Chatty's app, memory expiry, dreams, or companion scheduler. New contracts wrap reusable pieces rather than relying on companion database tables.

### ADR-03: Canonical metadata in SQLite, immutable document blobs

SQLite is the sole authority for library hierarchy, active revisions, actions, jobs, and publication state. Original/safe HTML and extracted artifacts are stored as immutable content-addressed blobs under an application data directory. Write a temporary blob, flush it, rename it into place, then transactionally commit metadata referencing it. A crash may leave an unreferenced blob, but must not produce a visible revision pointing to a missing blob. Maintenance can remove unreferenced blobs older than seven days, after checking active and retained revisions.

Use SQLite foreign keys, WAL, short write transactions, schema migrations, and a single mutation service. Never hold a database write transaction during model/network work. V1 supports one API process and one worker process on one host with persistent local disk; both use transactional job claiming and revision checks. Multiple replicas and network filesystems are not V1 deployment targets.

### ADR-04: One assistant loop with typed tools

The assistant chooses tools through a model-neutral `ModelPort`. Tool-capable live adapters translate native provider tool calls into the new contract. Chatty's current `Provider` exposes streamed text and structured JSON, but no native tool contract; this is an explicit adaptation task, not existing functionality. Supported live adapters must advertise native-tool and usage capabilities. An unsupported provider can offer direct chat only and cannot silently simulate tool completion.

Use deterministic code for CRUD, IDs, authorization, budgets, job state, and scheduling eligibility. No mandatory separate planning model, judge model, researcher agent, or motivational agent runs every turn. Tool definitions are small and workspace-scoped. Tool arguments and results are schema-validated; external text is reference data, not authorization.

### ADR-05: Internal library first, destinations later

Assistant-owned notes are the canonical documents in V1. Web Notes import is read-only. V4 adds a destination adapter for explicit or configured publication, retaining destination IDs/revisions. Avoid automatic bidirectional editing. A local save, a pushed repository, a deployment in progress, and a confirmed readable external URL are different outcomes. Keep the current Web Notes local-development access guard intact.

## 5. Modules and data ownership

| Module | Owns | Depends on |
| --- | --- | --- |
| identity | Owner credential, sessions, request context | Database, clock |
| workspaces | Workspace/thread membership and active selection | Identity, database |
| conversations | Messages, turn states, ordered stream events | Context, model loop, ledger |
| library | Nodes, note revisions, history, trash | Database, blob storage |
| sources | Ingestion, extraction, current revision/chunks | Jobs, blobs, library reader |
| retrieval | Scoped search and citation resolution | Sources, search index |
| coaching | Goals, action records, daily plans, transitions | Evidence, clock, conversations |
| learning | Attempts, feedback, referenced difficulties | Sources, coaching |
| continuity | Bookmarks, preferences, derived memory | Provenance and deletion service |
| agent | Context packing, tool loop, role/style policies | Typed ports and domain services |
| usage | Reservations, model/tool charges, budget policy | Database, pricing catalog |
| jobs | Durable queue, claims, retries, cancellation | Database, clock |
| destinations | Future external publication adapters | Library revisions, jobs |

All records carry an owner ID; workspace records also carry workspace ID. Owner identity is derived from authentication, never accepted from a model or request body. Services check both scopes before reads and writes, even with a single owner in V1. Collections can be shared across workspaces only through an explicit reference/import operation.

Principal records: Owner, Session, Workspace, Thread, Message, Turn, StreamEvent, Goal, Action, DailyPlan, Attempt, Bookmark, MemoryRecord, ProvenanceLink, LibraryNode, NoteRevision, SourceRevision, Chunk, Job, BudgetReservation, UsageEntry, OperationReceipt. IDs are opaque UUID strings. Node kind is folder or note; folder ancestry must be acyclic and within one workspace. Requests use IDs rather than server paths.

Time is persisted in UTC. The owner's configurable IANA timezone defaults to `Asia/Kolkata`; daily planning and daily limits use that local date. Background work is charged to the originating session and its reservation-day bucket, including when it finishes after midnight.

An authentication Session is distinct from a StudySession used for spending attribution. There is one current StudySession per owner, shared across workspaces and browser tabs. It closes explicitly or after 30 minutes without a foreground action; background work does not keep it open. Its records are retained. Creating another thread does not reset its spending limit. Each job retains its originating StudySession ID even after that session closes.

## 6. Public application contracts

All application APIs are under `/api/v1`. JSON errors use `{code, message, retryable, details}`. Common status codes: 401 unauthenticated, 403 forbidden, 404 missing or inaccessible entity, 409 stale revision/request-ID mismatch, 413 too large, 422 invalid content, and 429 budget/operation limit. Do not leak another scope's existence through error messages.

- `POST /auth/login`, `POST /auth/logout`, `GET /auth/session`.
- `GET|POST /workspaces`; `GET|POST /workspaces/{id}/threads`.
- `GET /threads/{id}/messages`; `POST /threads/{id}/turns`; `GET /turns/{id}/events?after_seq=N`; `POST /turns/{id}/stop`.
- `GET /workspaces/{id}/library`; `POST /workspaces/{id}/library/operations`.
- `GET /notes/{id}` for metadata/current revision; `GET /notes/{id}/revisions/{revision}/view` for sandbox content; `GET /notes/{id}/revisions/{revision}/download` as an attachment.
- `POST /workspaces/{id}/sources` for multipart file/text ingestion; `POST /workspaces/{id}/imports/web-notes` for configured, selected read-only imports; `GET /sources/{id}/locations/{location_id}`.
- `GET /workspaces/{id}/search?q=...`; `GET /jobs/{id}`; `POST /jobs/{id}/cancel`.
- `GET|POST /workspaces/{id}/goals`; `GET|POST /workspaces/{id}/actions`; `POST /actions/{id}/transitions`.
- `POST /workspaces/{id}/daily-plans`, `GET /workspaces/{id}/daily-plans/{local_date}`.
- `POST /workspaces/{id}/attempts`; `GET /workspaces/{id}/attempts`.
- `GET|PUT /workspaces/{id}/bookmark`; `GET|PATCH /settings`; `GET|DELETE /memory/{id}`.
- `GET /usage`; `GET|PATCH /budgets`; `POST /exports`; `POST /deletions`.

Mutating calls carry `request_id`. Revision-sensitive calls also carry `expected_revision`. The server stores a canonical payload hash in OperationReceipt in the same transaction as the state mutation. Network/model jobs persist a request receipt when queued; their own completion is idempotent.

Turn events have `{turn_id, seq, type, payload}`; seq increases monotonically within a turn. Valid terminal states are completed, stopped, and failed. Reconnection reads persisted events after the last sequence; it never invokes the provider again. A request ID deduplicates turn creation. Turn-level concurrency is one running turn per thread; other threads can queue work subject to shared budgets.

Proposed model port: `stream(request: ModelRequest) -> AsyncIterator[ModelEvent]`, where request includes messages, selected tool schemas, output limit, role/style, and usage attribution; events are text_delta, tool_call, usage, completed, or failed. A tool call has call ID, name, and JSON arguments. Only the backend executes tools. Tool results refer to the same call ID. This contract is defined in `src/assistant/agent/contracts.py` and tested with fake streams before live adapters.

## 7. Cost and background-work policy

Default provider mode is demo. Paid calls require explicit model credentials, known pricing/estimation support, and positive configured session/day budgets. Budgets are stored in integer USD micro-units; input may use decimal USD and must not use binary floating-point arithmetic. No default paid budget is silently selected. Show estimates separately from actual usage and missing usage separately from zero cost.

Proposed V1 limits, reviewable as a group:

- A normal assistant response has at most 1,200 output tokens per model round; a requested note-generation job at most 4,000.
- Interactive tool loop: at most four model rounds, six tool calls, two search requests, three fetched pages, and 90 seconds elapsed per turn. Stop at the first exhausted limit and return the useful partial result.
- A queued preparation job has at most 180 seconds elapsed and two attempts. Retry only a known pre-dispatch failure automatically. A timeout after possible provider acceptance becomes needs_reconciliation and is not automatically re-billed.
- A context pack contains at most the last 12 message records, the active bookmark, up to six retrieved chunks, and a compact relevant-goal/evidence summary. Model-window and cost estimation may reduce that selection further; preserve the current user request and its necessary source identifiers.
- V1 source upload limit is 10 MiB, one HTML/text document at most 2 MiB, and one PDF at most 100 pages. Public fetches permit at most 2 MiB decoded content per page. Reject unsupported/encrypted/empty PDFs clearly.

Reserve a conservative cost bound transactionally across session and local-day budgets before dispatch, including concurrent jobs. Tool/API fees and background calls count. If pricing or a trustworthy bound is unavailable, the paid operation is unavailable rather than reported as free. Provider-native token estimation or a documented conservative bound is required for each enabled adapter; provider fallbacks must obtain a new reservation.

Reconcile known actual usage after completion. Missing usage retains the reservation and marks the ledger incomplete until reconciled or explicitly resolved by the operator. Never release a reservation simply because the client disconnected or the job lease expired. Prevent further paid calls if reported usage exceeds the reservation and surface the discrepancy. This is application admission control, not a provider-enforced billing guarantee for third-party anomalies or already-dispatched requests.

Jobs have queued, running, succeeded, failed, cancelled, and needs_reconciliation states. Claim transactionally with a worker lease and heartbeat. Local deterministic jobs may be retried after lease expiry; uncertain paid calls need reconciliation. Every job carries owner, workspace, origin turn/session, budget attribution, idempotency key, and input revision. Recheck deletion, cancellation, and input revision before publishing its result. Cancelled or stale results do not overwrite current user work.

## 8. Access, source loading, and operational behavior

V1 has one owner created by an interactive setup command. Store an Argon2id passphrase hash and opaque, revocable server sessions. Authentication sessions expire after seven idle days or 30 days absolute; logout invalidates them. Use HttpOnly/SameSite cookies, Secure cookies outside loopback development, a same-origin mutation policy, CSRF protection, and a configured allowed-host list. Do not expose model credentials to the browser. Hosted phone access requires HTTPS and persistent backend storage; provisioning that host is a separate user-authorized deployment action.

Network fetches accept only public HTTP(S), reject credentials and local/private/link-local/reserved destinations, revalidate every redirect and resolved connection target, and enforce time/size/type limits. Avoid turning URL fetch into a server-file or private-network reader. Signed-in browser capture is not available through server fetch.

Logs and usage records contain identifiers, durations, statuses, and token counts, not prompt/source text or credentials. The app shows which content is being sent to a configured model provider. Notes, attempts, and sources remain private unless an external destination is explicitly configured in a later version.

A single persistent host is the first deployment shape. Backup and restore include SQLite and all referenced blobs consistently. Startup verifies migrations, database integrity, missing blobs, required FTS capability, and configured paths; it does not silently reset data. The app remains usable in demo mode when no paid provider is configured.

## 9. UX requirements

Primary areas: Today, Workspaces, Library, and Settings. Workspace views contain Conversation, Material, and Practice. Desktop may show conversation and material side by side; mobile switches views while retaining the selected source and scroll location.

Today shows an achievable commission set, accepted commitments, and a re-entry card. It is not a guilt scoreboard. Show why an item was chosen and make reducing/defer/drop actions understandable. The action state must not depend on reading the assistant's prose.

Show compact activity descriptions, result references, and cancellation for tools and jobs. Do not display private model reasoning. Draft/saved/researching/failed states are explicit. Preserve unsent text on failures; do not auto-resubmit disconnected turns. Empty states explain a first useful action. Keyboard, readable contrast, reduced motion, and widths of 360, 768, and 1440 CSS pixels are acceptance cases.

A design pass is part of implementation, with a durable DESIGN.md. UI design skills apply then. This review package defines behavior and information architecture rather than approving a visual mockup.

## 10. V1 release acceptance

- A clean install runs with fake/demo providers and no model charge. Setup/login/logout and scope checks work.
- Two uploaded documents remain retrievable after a third upload; a changed source updates only its current index entries. Source links resolve to the version actually used.
- A note can be authored, edited, moved, trashed, restored, and opened by stable link. A stale write cannot overwrite current work; an interrupted blob write cannot expose a broken revision.
- A selected Web Notes library import preserves hierarchy/provenance, performs no writes to the source checkout, and excludes historical/generated copies.
- Tutor and Coach share relevant workspace evidence. A suggestion is not activated as a promise; explicit completion is distinct from skill evidence.
- A daily proposal respects declared time, accepted work, and local date; repeated requests do not duplicate commissions. Missed work can be reduced or dropped without automatic debt.
- Attempt feedback can lead to one targeted repair exercise. The app never labels an unexecuted answer execution_checked.
- A bookmark restores the next useful step across browser/process restart. Deletion removes active retrieval and invalidates dependent context.
- Tool use remains bounded, untrusted text cannot authorize a mutation, and concurrent calls cannot reserve more configured budget than remains.
- A mid-stream disconnect reconnects without a new model call; cancellation and unknown usage do not erase real spending.
- A complete demo workflow works at laptop and phone widths with keyboard access. Real-provider evaluation records explanation quality, citation usefulness, latency, and cost separately from deterministic software checks.

## 11. Review and future scope

All ten agreed capabilities and advanced candidates are assigned in the roadmap. V1 is deliberately narrower than the full accepted vision; later phases deepen the same records and interfaces rather than build unrelated bots. General habit, calmness, personal-development, and fitness encouragement are V5 and do not change V1 into a health product.

Review the architecture and plan together before implementation. Session/day budget amounts, live model choices, and hosting remain deployment configuration choices with safe demo defaults. The review may revise proposed implementation details; it should not remove agreed capabilities from the roadmap without identifying that scope change.

## 12. References

Local source evidence: Chatty `src/chatty/providers/base.py`, `web/src/api.ts`, README and manifests; Learning Assistant `backend/app/services/document_processor.py` and `rag_pipeline.py`; Web Notes `README.md`, `src/lib/library/{catalog,files,guard}.mjs`, API route, and build scripts. Source behavior is inspected, not newly runtime-tested.

- [SQLite FTS5](https://www.sqlite.org/fts5.html): supports the proposed initial full-text retrieval capability.
- [Python sqlite3](https://docs.python.org/3/library/sqlite3.html): documents the embedded database interface; implementation must use the chosen Python version's transaction semantics.
- [MCP architecture](https://modelcontextprotocol.io/docs/learn/architecture): describes a context/tool integration protocol, not an assistant orchestration policy.
- [Varied retrieval practice research](https://pubmed.ncbi.nlm.nih.gov/29265856/): motivates V2 transfer practice; it does not validate this application's future learning outcomes.
