# Personal Assistant — Product and Architecture Specification

Date: 2026-10-22. Status: revision 2, after the owner's independent review on 22 October 2026 (decisions recorded in the "Assistant plan review" doc, Parts 3 and 4). Revision 1 is kept in `docs/archive/2026-10-22-pre-review/`. No product code is implemented; implementation starts only after the owner approves this revision.

Companion documents: [roadmap](../../roadmap.md), [V1 implementation plan](../plans/2026-10-22-v1-implementation.md), [review brief](../../review/2026-10-22-review-brief.md).

## 1. Purpose and success

Create a personal assistant that helps its owner understand material, practise useful skills, choose achievable next actions, and improve as a person over time. It has two sides that share one memory of the owner:

- **Learning:** Tutor and Coach. It contributes explanations and research beyond supplied sources, writes personalised study guides, reviews the owner's own notes, and remembers what was attempted and what helped.
- **Me:** a personal mentor focused on the owner's betterment: daily routine, personal goals, habits, focus, movement, calm, and time away from the phone. It is a mentor and advisor, not a secretary: arranging meetings, calls, or contacting people is out of scope.

The core learning loop is: discuss → understand → attempt → observe → improve notes and next actions → revisit. The core personal loop is: know the routine → suggest a small achievable step → remind at the right moment → reflect → adjust. The product's value comes from continuity between these steps. A generated study guide is not evidence that the owner mastered its contents; a completed task is not automatically an independently demonstrated skill.

Primary user: the owner of this project. V1 is a single-owner application that runs locally on the owner's Mac and is used in a laptop browser. A small phone companion (notifications, reminders, today's commissions and to-dos with status) is roadmap V2 scope; in V1, timed reminders reach the phone through the owner's calendar. Public signup, teams, arbitrary autonomous desktop access, email sending, and phone calls are excluded.

V1 succeeds when the owner can complete onboarding, bring multiple sources (including direct read-only access to existing notes folders), ask a concise question, inspect cited sections, read a personalised study guide, write their own notes and get a marked review, receive a realistic commission and a fitting personal suggestion, get reminders at the right time, submit an attempt, and resume the work after closing the browser. Progress must survive process restart and must not depend on the original Chatty or Web Notes servers running.

## 2. Product roles and initiative

Tutor, Coach, and Mentor are active in V1. Interviewer follows directly after V1 (roadmap V2), because the owner wants to prepare for interviews early. Thinking Partner and Workshop Partner become structured activities later. They share the owner's records, with relevant context selected per workspace; they do not require separate copies of personal history or separate concurrent agents. Personal ("Me") records are not included in learning or interview context unless the owner allows it.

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

### 3.2 Internal library: study guides and my notes

The assistant's library is the owner's canonical library from V1 onward. Existing Web Notes content stays where it is as a live read-only source (§3.3).

The library holds two kinds of document, kept clearly apart:

| | Study guide | My note |
| --- | --- | --- |
| Author | The assistant | The owner, in their own words |
| Made from | Sources, research, and general knowledge, written for how the owner learns | What the owner understood from a guide, source, or session |
| Purpose | Reading material | The owner's understanding and reference |
| Changes | Regenerated or revised on request, with revision history | Never overwritten; the assistant proposes and the owner accepts |

Note review:

1. The owner writes a note beside a study guide or source, as roughly as they like, and requests a review.
2. The assistant returns a `NoteReview` containing marks anchored to spans of the owner's text, without changing it. Mark kinds: `mistake` (red: a misunderstanding, with a short correction), `missed` (amber: an important point left out, with a link to where it appears), `clarity` (blue: correct but could be clearer, with a suggested wording), and `good` (green: well put). Each mark has a message and an optional resolved source reference.
3. The owner can accept a polished version that keeps their points and structure and fixes or fills the marked places. The original draft stays as an earlier revision.
4. `mistake` and `missed` marks are stored as learning evidence (a review is an attempt with evidence type `rubric_reviewed`). A repeated mistake can produce a repair exercise; missed points can produce recall items (§3.4).
5. The owner can dispute a mark; the dispute is stored with the review and the mark is shown as disputed.

General library behavior:

- Nested folders holding both kinds of page; create, move, rename, reorder, trash, restore, and revision history. Stable IDs determine links, so moving or renaming a page does not break its URL.
- Standard study pages use a shared template for concise prose, code, comparisons, examples, and optional practice. Custom HTML documents are supported as artifacts; executable custom interactivity is V3.
- V1's safe reader uses the application's shared reading stylesheet and sanitized semantic content. It preserves the original document for download, but does not execute or embed arbitrary source CSS/JavaScript. More faithful isolated custom styling and interactivity are V3; AI-authored standard HTML pages can still be complete, styled standalone exports.
- A published-in-app note is privately readable in the assistant library. This is different from an externally published website.
- Preserve source HTML separately from extracted text and safe presentation. V1 custom HTML preview disables scripts, forms, embedded frames, external resource loading, and navigation that escapes the viewer. The app renders generated content in a sandboxed, unprivileged document with a restrictive content policy, never as application markup. Source HTML can be downloaded by the owner; it is not served as an executable same-origin page.
- Standard page generation reuses styling rather than asking a model to recreate the app shell. Display source references and supplementary explanations where useful.
- Edits require an expected revision and a request ID. Stale writes return a conflict with the current revision. Retrying the same request ID and same payload returns the original result; reuse with a different payload is a conflict.

Library mutations compare `expected_revision` against the workspace library-tree revision. A note-content edit additionally supplies `expected_note_revision` against the current immutable note revision. Mutation results return `library_revision` and `note_revision` separately. Both checks and the operation receipt occur in one metadata transaction.

### 3.3 Sources and retrieval

- **Source folders (primary).** The owner lists local folders in settings; the first is the Web Notes library. The assistant indexes them read-only and never writes to them. Only folders listed in settings are readable; models and API requests cannot submit arbitrary paths. On startup and at a configurable interval (default five minutes) it re-reads only files whose content hash changed, so the owner's edits appear without re-importing. A removed file deactivates its chunks.
- A Web Notes source folder is read through `Library/catalog.json` for hierarchy, order, and titles, and through its canonical content files. History, trash, and generated duplicates are skipped and reported. Plain folders are read as HTML, Markdown, text, and digital PDF files.
- V1 also accepts pasted text and uploaded HTML/text/PDF for one-off material. PDF support starts with digital text; optional OCR is later. Upload failures explain the limitation and preserve the rest of the library.
- Public web search and page fetch use the model provider's built-in web search and web fetch tools inside the assistant loop (§7). The owner can also save a public URL as a source, which uses the application's own bounded fetcher (§8). A Brave Search adapter is later scope. Browser-authenticated pages and subscription-content capture are V4.
- Chunk HTML by headings while preserving code, tables, lists, and source anchors. Store original revision, extraction version, content hash, and chunk locations. A changed source replaces only that source's active chunks. Other documents remain searchable.
- Start with SQLite FTS5 search plus exact title/ID matches. Optional local embeddings can be enabled in V3 after measuring retrieval gaps; do not make hosted embeddings, a cross-encoder, or query rewriting mandatory for V1. The retrieval API leaves room for hybrid ranking.
- Old revision references remain readable until explicitly deleted. Default retrieval searches current, non-trashed sources only. Deleted or forbidden material is filtered before prompt construction.

### 3.4 Goals, commissions, and attempts

- Store goals, suggestions, commitments, and unresolved questions as different kinds of action record. Every assistant-created action records its origin and reason.
- A daily commission has a goal, reason, effort estimate, finish condition, relevant material links, and an optional smaller version. Default proposal: one primary commission, one short review, and one optional stretch. This is a maximum of three suggested items, not a quota to fill.
- The user supplies available minutes; do not infer fitness, fatigue, or time availability from laptop activity. A proposal's estimated effort must fit that declared budget. A light day may contain one small item or no new work.
- Available minutes come from a saved weekly availability pattern (set during onboarding); the owner is asked only when today differs. Today prepares the day's proposal when first opened for a local date or when the morning reminder fires. Opening the view again does not create repeated paid generations.
- The short-review slot of a daily plan is filled from **recall items**: 3 to 5 questions the assistant proposes when a study guide is read, a note review finishes, or an attempt is recorded. Each accepted item returns at growing intervals (1, 3, 7, 21, then 60 days); a failed recall resets it to 1 day. Fuller adaptive scheduling and varied transfer practice remain later scope.
- **Personal to-dos** are actions of kind `todo` that need no learning goal (for example, paying a bill). They have an optional due time, use the same states, and appear on Today.
- **Weekly check-in:** once a week (default Sunday evening, configurable) a short review across learning and personal goals: what got done, what was dropped, and next week's focus. It may propose goal changes; the owner accepts them explicitly.
- Existing accepted commitments are considered before new proposals. Generation uses a unique `(owner, local_date, plan_revision)` request key and never duplicates tasks after refresh. A changed daily plan creates a visible revision; it does not silently replace accepted work.
- Action states are suggested, accepted, in_progress, completed, deferred, and dropped. Deferral has an explicit date or no scheduled date. Do not automatically accumulate missed work as overdue debt.
- Attempts record the prompt/task, submitted answer or artifact, hints used, feedback, evidence type, and source revision. Evidence types are self_report, artifact_submitted, rubric_reviewed, and execution_checked. Only a real execution result can support execution_checked.
- Basic V1 practice targets an observed difficulty with one repair exercise. Rich varied transfer practice and misconception-pattern analysis are later scope. Store enough provenance now to support them.
- Model-graded feedback shows the rubric it used. The owner can dispute a grade; the dispute is stored as evidence too.
- Commissions, study guides, note reviews, repair exercises, and mentor suggestions have a one-tap useful / not useful signal, stored for later tuning.

### 3.5 Continuity, memory, and control

- A bookmark contains resolved points, current difficulty, active source/note references, and the next step. Show a short re-entry brief when returning to a workspace. Persist bookmarks explicitly or at a useful session boundary, not through a mandatory extra model call on every message. When a StudySession closes, a `write_bookmark` job writes one bookmark per workspace used in that session with the background (low-cost) model. In demo mode, or when the budget is exhausted, it writes a deterministic fallback from open actions and the last references.
- **About me.** Onboarding is a short first conversation that fills an editable "About me" profile: work hours and work location by weekday, routine anchors (wake, morning routine, lunch, evening, night routine, sleep target), weekly availability for study, chosen goals, preferred directness and language, what motivates the owner, and topics to avoid. Anything the assistant later infers about the owner is proposed on this page for approval, never stored silently.
- Keep owner preferences/goals, thread continuity, learning evidence, and source knowledge separate. Inferences have supporting references and can be corrected or removed. No mandatory knowledge-graph database is needed: explicit relationship rows are sufficient.
- Sessions and accepted tasks do not inherit Chatty's fading transcript policy. V1 keeps them until the owner deletes them. Optional memory can be edited, disabled, or forgotten.
- V1 export contains owner-readable JSON metadata and source/note files. Restore is operator-controlled, validates schema and content hashes, and creates a backup before replacement.
- Deleting a source removes its active retrieval entries and invalidates dependent summaries. Derived records retain an unavailable-reference marker where needed. Forgetting personal material additionally invalidates derived personal memory and bookmarks and offers deletion of referenced messages/notes; generated copies in owner-edited notes are listed so the operation is not falsely described as erasing all copies. Minimal financial ledger metadata has no prompt text. Exported files and operator backups require separate deletion.

### 3.6 Me: the personal mentor

The mentor brings the roadmap's general personal-development coaching into V1, grounded in the owner's real routine from About me. Every goal and nudge type is opt-in and can be paused at any time.

- **Routine nudges** inside work hours and routine anchors: eye breaks, stand-and-stretch, lunch, and an evening wind-down. Each type has its own on/off and interval and respects quiet hours.
- **Small daily suggestions** tied to personal goals the owner chose: for example a short walk, a few push-ups, a five-minute breathing or meditation session, or an hour with the phone in another room. Each has a smaller version. If the owner reports tiredness, illness, pain, or a request to stop, the mentor offers the smaller version, a rest, or nothing; it never escalates.
- **Reflection.** When the owner wants to talk through something frustrating or heavy: name what happened, look at it from another angle, and choose one small next step. The mentor helps the owner let go of frustration; it does not promise to remove negative emotions.
- **Weekly check-in** (§3.4) covers personal goals alongside learning goals.

Guardrails:

- The mentor is an advisor, not a therapist or doctor. It does not diagnose or prescribe treatment, training programmes, or diets.
- If the owner mentions self-harm, harm to others, or a crisis, it responds with care, encourages contacting someone they trust, and points to professional or emergency help. This path is covered by evaluation cases (Chatty's `crisis-gets-care` scenario is the model).
- Personal records (reflections, wellbeing goals) are kept out of learning and interview context unless the owner allows it.
- Missed habits produce a smaller next step, never guilt, debt, or a broken-streak penalty.
- Unbound remains a separate application for in-the-moment urge support. The mentor can suggest a phone-free block but does not replicate Unbound's companion, and the two share no data.

### 3.7 Reminders and calendar

- A reminder belongs to an accepted commission, a personal to-do with a due time, a routine nudge, the weekly check-in, or the optional morning "plan your day" prompt. Suggestions never trigger reminders.
- Scheduling is deterministic code with no model call. Limits: quiet hours (default 22:00 to 08:00 local), at most three action reminders per day (routine nudges have their own per-type intervals), and snooze or skip on every reminder.
- A missed reminder never escalates. If the laptop was asleep or the app was closed, reminders that fell due are collapsed into one catch-up card the next time the app runs, offering shrink, defer, or drop for each item.
- Delivery goes through a `ReminderChannel` port. V1 channels: in-app cards, laptop browser notifications (optional), and **Google Calendar**. With the owner's explicit approval, the app writes timed reminders, routine blocks, and to-do due times as events in a dedicated "Assistant" calendar it creates, so the owner's phone shows them through the normal calendar app. It reads only that calendar. Removing or rescheduling an item updates or deletes its event. Calendar access can be revoked at any time.
- Later channels (phone companion push, Telegram bot) use the same port. Read-only Gmail access for things like bill due dates is a later, optional idea.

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
| Notes root | `fc13ccf2808ab720f4d5d313733800b84a24af3e` | Canonical content and metadata conventions; read as a live read-only source folder |
| Notes web | `a9ec3994e365792c6e02b53af3a7897089b5caac` | Library behaviors, existing test cases, HTML extraction approach |

Chatty and Learning Assistant were clean during inspection. Notes root and web have staged content changes; commit IDs do not describe those working trees completely. The implementation import must record selected file hashes, distinguish tracked code from personal content, and preserve original checkouts. Copy no `.git`, credentials, runtime databases, transcripts, embeddings, dependency trees, generated content, or archived worktrees. Preserve applicable source notices. Git initialization and code import happen only after plan review.

Import from Chatty only this allowlist, under the private `src/chatty` namespace: `pricing.py`, `providers/base.py`, `providers/anthropic_provider.py`, `providers/openai_compat.py`, and `providers/catalog.py`. These have no dependency on companion modules. Do not import `spending.py` (it depends on `personas`, `store`, and `events`), `providers/fake.py` (depends on `personas`), or `structured.py` (depends on `spending`); write the ledger, demo provider, and structured-call helper fresh in `src/assistant`, reusing their ideas. New application code lives in `src/assistant`; the new entry point mounts only assistant routes and jobs. Importing `assistant` must never load `chatty.personas`, `chatty.store`, or any memory, dreams, or companion scheduler module. New contracts wrap reusable pieces rather than relying on companion database tables.

### ADR-03: Canonical metadata in SQLite, immutable document blobs

SQLite is the sole authority for library hierarchy, active revisions, actions, jobs, and publication state. Original/safe HTML and extracted artifacts are stored as immutable content-addressed blobs under an application data directory. Write a temporary blob, flush it, rename it into place, then transactionally commit metadata referencing it. A crash may leave an unreferenced blob, but must not produce a visible revision pointing to a missing blob. Maintenance can remove unreferenced blobs older than seven days, after checking active and retained revisions.

Use SQLite foreign keys, WAL, short write transactions, schema migrations, and a single mutation service. Never hold a database write transaction during model/network work. V1 supports one API process and one worker process on one host with persistent local disk; both use transactional job claiming and revision checks. Multiple replicas and network filesystems are not V1 deployment targets.

### ADR-04: One assistant loop with typed tools

The assistant chooses tools through a model-neutral `ModelPort`. Tool-capable live adapters translate native provider tool calls into the new contract. Chatty's current `Provider` exposes streamed text and structured JSON, but no native tool contract; this is an explicit adaptation task, not existing functionality. Supported live adapters must advertise native-tool and usage capabilities. An unsupported provider can offer direct chat only and cannot silently simulate tool completion.

V1 ships one live tool-capable adapter (Anthropic) plus the demo provider. Other adapters can be added when a cheaper model is wanted. The model request carries system content as ordered blocks with cache hints, laid out stable (role and style policy), then slow (About me, goals), then volatile (time, bookmark, retrieved context), following Chatty's `SpeakerRequest` caching layout, so repeated turns reuse the provider's prompt cache. Public web research uses the provider's built-in server-side web search and web fetch tools inside the same loop; their usage and fees are reported in the same response and charged through the same reservation.

Two model tiers are configured: a conversation model and a lower-cost background model (bookmarks, recall items, classification). Model choice and the daily spending cap are configuration set at setup; demo remains the default.

Use deterministic code for CRUD, IDs, authorization, budgets, job state, and scheduling eligibility. No mandatory separate planning model, judge model, researcher agent, or motivational agent runs every turn. Tool definitions are small and workspace-scoped. Tool arguments and results are schema-validated; external text is reference data, not authorization.

### ADR-05: Internal library first, destinations later

The assistant's library (study guides and my notes) is the owner's canonical library from V1 onward. Web Notes becomes an archive, read live and read-only as a source folder; new notes are written in the assistant. V4 adds a destination adapter for explicit or configured publication, retaining destination IDs/revisions. Avoid automatic bidirectional editing. A local save, a pushed repository, a deployment in progress, and a confirmed readable external URL are different outcomes. Keep the current Web Notes local-development access guard intact.

## 5. Modules and data ownership

| Module | Owns | Depends on |
| --- | --- | --- |
| identity | Owner credential, sessions, request context | Database, clock |
| workspaces | Workspace/thread membership and active selection | Identity, database |
| conversations | Messages, turn states, ordered stream events | Context, model loop, ledger |
| library | Nodes (study guides, my notes), revisions, note reviews and marks, history, trash | Database, blob storage |
| sources | Source folders and scans, uploads, extraction, current revision/chunks | Jobs, blobs, library reader |
| retrieval | Scoped search and citation resolution | Sources, search index |
| coaching | Goals, actions (including to-dos), daily plans, weekly check-ins, transitions | Evidence, clock, conversations |
| learning | Attempts, feedback, disputes, recall items, referenced difficulties | Sources, coaching |
| continuity | Bookmarks, About me profile, preferences, derived memory | Provenance and deletion service |
| mentor | Routine items, personal goals, suggestions, reflections | Profile, coaching, reminders |
| reminders | Reminder schedule, quiet hours, caps, catch-up, delivery channels | Clock, jobs, calendar |
| calendar | Google Calendar connection and the dedicated "Assistant" calendar's events | Reminders, credentials store |
| agent | Context packing, tool loop, role/style policies | Typed ports and domain services |
| usage | Reservations, model/tool charges, budget policy | Database, pricing catalog |
| jobs | Durable queue, claims, retries, cancellation | Database, clock |
| destinations | Future external publication adapters | Library revisions, jobs |

All records carry an owner ID; workspace records also carry workspace ID. Owner identity is derived from authentication, never accepted from a model or request body. Services check both scopes before reads and writes, even with a single owner in V1. Collections can be shared across workspaces only through an explicit reference/import operation.

Principal records: Owner, Session, Workspace, Thread, Message, Turn, StreamEvent, Profile, Goal, Action, DailyPlan, WeeklyCheckIn, Attempt, Dispute, RecallItem, Bookmark, MemoryRecord, ProvenanceLink, LibraryNode, NoteRevision, NoteReview, ReviewMark, SourceFolder, SourceRevision, Chunk, RoutineItem, Reflection, Reminder, CalendarLink, Feedback, Job, BudgetReservation, UsageEntry, OperationReceipt. IDs are opaque UUID strings. Node kind is folder, study_guide, or my_note; folder ancestry must be acyclic and within one workspace. Personal (Me) records carry a `personal` scope flag that context packing excludes from learning contexts unless the owner allows it. Requests use IDs rather than server paths.

Time is persisted in UTC. The owner's configurable IANA timezone defaults to `Asia/Kolkata`; daily planning and daily limits use that local date. Background work is charged to the originating session and its reservation-day bucket, including when it finishes after midnight.

An authentication Session is distinct from a StudySession used for spending attribution. There is one current StudySession per owner, shared across workspaces and browser tabs. It closes explicitly or after 30 minutes without a foreground action; background work does not keep it open. Its records are retained. Creating another thread does not reset its spending limit. Each job retains its originating StudySession ID even after that session closes.

## 6. Public application contracts

All application APIs are under `/api/v1`. JSON errors use `{code, message, retryable, details}`. Common status codes: 401 unauthenticated, 403 forbidden, 404 missing or inaccessible entity, 409 stale revision/request-ID mismatch, 413 too large, 422 invalid content, and 429 budget/operation limit. Do not leak another scope's existence through error messages.

- `POST /auth/login`, `POST /auth/logout`, `GET /auth/session`.
- `GET|POST /workspaces`; `GET|POST /workspaces/{id}/threads`.
- `GET /threads/{id}/messages`; `POST /threads/{id}/turns`; `GET /turns/{id}/events?after_seq=N`; `POST /turns/{id}/stop`.
- `GET /workspaces/{id}/library`; `POST /workspaces/{id}/library/operations`.
- `GET /notes/{id}` for metadata/current revision; `GET /notes/{id}/revisions/{revision}/view` for sandbox content; `GET /notes/{id}/revisions/{revision}/download` as an attachment.
- `POST /notes/{id}/reviews`; `GET /notes/{id}/reviews/{review_id}`; `POST /reviews/{id}/accept`; `POST /reviews/{id}/marks/{mark_id}/dispute`.
- `POST /workspaces/{id}/sources` for multipart file/text ingestion; `GET|POST|DELETE /source-folders` (folder paths are set here only, by the owner in settings); `POST /source-folders/{id}/scan`; `GET /sources/{id}/locations/{location_id}`.
- `GET|PUT /profile` (About me); `POST /onboarding/turns`.
- `GET|POST /routine-items`; `GET|POST /reflections`; `GET /recall-items/due`; `POST /recall-items/{id}/results`; `POST /weekly-checkins`.
- `GET|POST /reminders`; `POST /reminders/{id}/snooze|skip`; `GET /reminders/catch-up`; `POST /calendar/connect`; `DELETE /calendar`.
- `POST /feedback` for the useful / not useful signal.
- `GET /workspaces/{id}/search?q=...`; `GET /jobs/{id}`; `POST /jobs/{id}/cancel`.
- `GET|POST /workspaces/{id}/goals`; `GET|POST /workspaces/{id}/actions`; `POST /actions/{id}/transitions`.
- `POST /workspaces/{id}/daily-plans`, `GET /workspaces/{id}/daily-plans/{local_date}`.
- `POST /workspaces/{id}/attempts`; `GET /workspaces/{id}/attempts`.
- `GET|PUT /workspaces/{id}/bookmark`; `GET|PATCH /settings`; `GET|DELETE /memory/{id}`.
- `GET /usage`; `GET|PATCH /budgets`; `POST /exports`; `POST /deletions`.

Mutating calls carry `request_id`. Revision-sensitive calls also carry `expected_revision`. The server stores a canonical payload hash in OperationReceipt in the same transaction as the state mutation. Network/model jobs persist a request receipt when queued; their own completion is idempotent.

Turn events have `{turn_id, seq, type, payload}`; seq increases monotonically within a turn. Valid terminal states are completed, stopped, and failed. Reconnection reads persisted events after the last sequence; it never invokes the provider again. A request ID deduplicates turn creation. Turn-level concurrency is one running turn per thread; other threads can queue work subject to shared budgets.

Proposed model port: `stream(request: ModelRequest) -> AsyncIterator[ModelEvent]`, where request includes ordered system blocks with cache hints, messages, selected tool schemas (including provider server tools), output limit, model tier, role/style, and usage attribution; events are text_delta, tool_call, usage, completed, or failed. A tool call has call ID, name, and JSON arguments. Only the backend executes tools. Tool results refer to the same call ID. This contract is defined in `src/assistant/agent/contracts.py` and tested with fake streams before live adapters.

## 7. Cost and background-work policy

Default provider mode is demo. Paid calls require explicit model credentials, known pricing/estimation support, and positive configured session/day budgets. Budgets are stored in integer USD micro-units; input may use decimal USD and must not use binary floating-point arithmetic. No default paid budget is silently selected. Show estimates separately from actual usage and missing usage separately from zero cost.

Proposed V1 limits, reviewable as a group:

- A normal assistant response has at most 1,200 output tokens per model round; a requested study-guide job at most 4,000; a note review at most 2,500.
- Interactive tool loop: at most four model rounds, six tool calls, two search requests, three fetched pages, and 90 seconds elapsed per turn. Stop at the first exhausted limit and return the useful partial result.
- A queued preparation job has at most 180 seconds elapsed and two attempts. Retry only a known pre-dispatch failure automatically. A timeout after possible provider acceptance becomes needs_reconciliation and is not automatically re-billed.
- A context pack contains at most the last 12 message records, the active bookmark, up to six retrieved chunks, and a compact relevant-goal/evidence summary. Model-window and cost estimation may reduce that selection further; preserve the current user request and its necessary source identifiers.
- V1 source upload limit is 10 MiB, one HTML/text document at most 2 MiB, and one PDF at most 100 pages. Public fetches permit at most 2 MiB decoded content per page. Reject unsupported/encrypted/empty PDFs clearly.

Reserve a conservative cost bound transactionally across session and local-day budgets before dispatch, including concurrent jobs. Tool/API fees and background calls count. If pricing or a trustworthy bound is unavailable, the paid operation is unavailable rather than reported as free. Provider-native token estimation or a documented conservative bound is required for each enabled adapter; provider fallbacks must obtain a new reservation.

Reconcile known actual usage after completion. Missing usage retains the reservation and marks the ledger incomplete until reconciled or explicitly resolved by the operator. Never release a reservation simply because the client disconnected or the job lease expired. Prevent further paid calls if reported usage exceeds the reservation and surface the discrepancy. This is application admission control, not a provider-enforced billing guarantee for third-party anomalies or already-dispatched requests.

Jobs have queued, running, succeeded, failed, cancelled, and needs_reconciliation states. Claim transactionally with a worker lease and heartbeat. Local deterministic jobs may be retried after lease expiry; uncertain paid calls need reconciliation. Every job carries owner, workspace, origin turn/session, budget attribution, idempotency key, and input revision. Recheck deletion, cancellation, and input revision before publishing its result. Cancelled or stale results do not overwrite current user work.

## 8. Access, source loading, and operational behavior

V1 has one owner created by an interactive setup command and runs on the owner's Mac, bound to 127.0.0.1 by default. On loopback, the app still derives an `OwnerContext` for every request and keeps owner and workspace scoping, a same-origin mutation policy, and CSRF protection, but does not ask for a passphrase. Binding to any non-loopback address requires an initialised owner and enables passphrase login: an Argon2id hash, opaque revocable sessions (seven idle days, 30 days absolute), HttpOnly/SameSite/Secure cookies, and a configured allowed-host list. Do not expose model or calendar credentials to the browser. A phone companion and hosted access are later scope; provisioning a host is a separate user-authorized action.

Google Calendar access uses OAuth with the narrowest scope that lets the app create and manage its own "Assistant" calendar; tokens are stored locally, outside exported data, and are revocable from settings.

Source folders are read with the app's own file reader, restricted to the folders listed in settings after resolving symlinks; anything resolving outside them is skipped.

Network fetches accept only public HTTP(S), reject credentials and local/private/link-local/reserved destinations, revalidate every redirect and resolved connection target, and enforce time/size/type limits. Avoid turning URL fetch into a server-file or private-network reader. Signed-in browser capture is not available through server fetch.

Logs and usage records contain identifiers, durations, statuses, and token counts, not prompt/source text or credentials. The app shows which content is being sent to a configured model provider. Notes, attempts, and sources remain private unless an external destination is explicitly configured in a later version.

The owner's Mac is the V1 deployment shape. One command (`python -m assistant run`) starts the API and the worker together. Nothing runs while the Mac sleeps; due reminders are collapsed into a catch-up card on wake, and calendar events (already written ahead of time) still reach the phone. Backup and restore include SQLite and all referenced blobs consistently. Startup verifies migrations, database integrity, missing blobs, required FTS capability, and configured paths; it does not silently reset data. The app remains usable in demo mode when no paid provider is configured.

## 9. UX requirements

Primary areas: Today, Workspaces, Library, Me, and Settings. Workspace views contain Conversation, Material, and Practice. On desktop, conversation and material sit side by side, and a my-note editor can sit beside the study guide or source it is about. Note-review marks appear inline on the owner's text in red, amber, blue, and green, each with its message on hover or focus; colour is never the only signal (each mark also has an icon and a label). Me holds About me, routine, personal goals, and reflections. New items the assistant files land in one inbox where the owner accepts or corrects them with one tap.

Today shows learning commissions and personal items together: an achievable commission set, recall questions due, personal suggestions and to-dos, accepted commitments, any reminder catch-up card, and a re-entry card. It is not a guilt scoreboard. Show why an item was chosen and make reducing/defer/drop actions understandable. The action state must not depend on reading the assistant's prose.

Show compact activity descriptions, result references, and cancellation for tools and jobs. Do not display private model reasoning. Draft/saved/researching/failed states are explicit. Preserve unsent text on failures; do not auto-resubmit disconnected turns. Empty states explain a first useful action. Voice input uses the browser's speech-to-text where available. Keyboard, readable contrast, reduced motion, and widths of 768, 1280, and 1440 CSS pixels are acceptance cases; a narrow 360-pixel layout must stay usable but is not optimised until the phone companion.

A design pass is part of implementation, with a durable DESIGN.md. UI design skills apply then. This review package defines behavior and information architecture rather than approving a visual mockup.

## 10. V1 release acceptance

- A clean install runs with fake/demo providers and no model charge. Loopback use needs no passphrase; a non-loopback bind refuses to start without an owner and then requires login. Scope checks work.
- Onboarding fills About me; an inferred fact appears as a proposal, not a stored fact.
- Two uploaded documents remain retrievable after a third upload; a changed source updates only its current index entries. Source links resolve to the version actually used.
- A configured Web Notes folder is indexed with its hierarchy and titles, performs no writes, skips history/trash/generated copies with a report, and picks up an edited page on the next scan without touching unchanged pages.
- A study guide and a my note can be authored, edited, moved, trashed, restored, and opened by stable link. A stale write cannot overwrite current work; an interrupted blob write cannot expose a broken revision.
- A note review returns anchored marks of all four kinds without altering the owner's text; accepting the polished version keeps the original as a revision; a disputed mark is stored and shown as disputed.
- Recall items fill the daily review slot at the stated intervals; a failed recall resets its interval.
- A personal to-do with a due time produces a reminder; quiet hours and the daily cap hold; three reminders missed while the app was closed produce one catch-up card. With calendar connected, creating, moving, and deleting a to-do creates, moves, and deletes its event in the "Assistant" calendar only.
- Mentor suggestions respect chosen goals, offer a smaller version, and stop on request. A crisis message gets the care response. Personal records do not appear in a learning context pack by default.
- Tutor and Coach share relevant workspace evidence. A suggestion is not activated as a promise; explicit completion is distinct from skill evidence.
- A daily proposal respects declared time, accepted work, and local date; repeated requests do not duplicate commissions. Missed work can be reduced or dropped without automatic debt.
- Attempt feedback can lead to one targeted repair exercise. The app never labels an unexecuted answer execution_checked.
- Closing a study session queues exactly one bookmark job per workspace used; demo mode writes the fallback bookmark. A bookmark restores the next useful step across browser/process restart. Deletion removes active retrieval and invalidates dependent context.
- Tool use remains bounded, untrusted text cannot authorize a mutation, and concurrent calls cannot reserve more configured budget than remains.
- A mid-stream disconnect reconnects without a new model call; cancellation and unknown usage do not erase real spending.
- Repeated turns in one thread reuse the cached system prefix (visible as cache-read tokens in live evaluation).
- A complete demo workflow works at laptop widths with keyboard access. Real-provider evaluation records explanation quality, citation usefulness, latency, and cost separately from deterministic software checks.

## 11. Review and future scope

All ten agreed capabilities and advanced candidates are assigned in the roadmap. Later phases deepen the same records and interfaces rather than build unrelated bots. Revision 2 moves the first form of general habit, calmness, routine, and movement encouragement into V1 as the Me mentor (§3.6), within the stated guardrails; it does not make V1 a health product. Deeper personal development (communication and confidence practice) stays in V5.

Review the architecture and plan together before implementation. Session/day budget amounts, live model choices, and hosting remain deployment configuration choices with safe demo defaults. The review may revise proposed implementation details; it should not remove agreed capabilities from the roadmap without identifying that scope change.

## 12. References

Local source evidence: Chatty `src/chatty/providers/base.py`, `web/src/api.ts`, README and manifests; Learning Assistant `backend/app/services/document_processor.py` and `rag_pipeline.py`; Web Notes `README.md`, `src/lib/library/{catalog,files,guard}.mjs`, API route, and build scripts. Source behavior is inspected, not newly runtime-tested.

- [SQLite FTS5](https://www.sqlite.org/fts5.html): supports the proposed initial full-text retrieval capability.
- [Python sqlite3](https://docs.python.org/3/library/sqlite3.html): documents the embedded database interface; implementation must use the chosen Python version's transaction semantics.
- [MCP architecture](https://modelcontextprotocol.io/docs/learn/architecture): describes a context/tool integration protocol, not an assistant orchestration policy.
- [Varied retrieval practice research](https://pubmed.ncbi.nlm.nih.gov/29265856/): motivates V3 transfer practice; it does not validate this application's future learning outcomes.
