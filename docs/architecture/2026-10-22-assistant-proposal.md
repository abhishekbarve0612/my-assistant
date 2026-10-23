# Personal assistant architecture proposal

Status: draft for discussion; application code has not been copied or modified.

Superseded for implementation by the [formal specification](../superpowers/specs/2026-10-22-personal-assistant-design.md) and [versioned roadmap](../roadmap.md). In particular, the formal design adapts library behaviors into the Python backend rather than keeping the exploratory Node worker described below. This file preserves the earlier reasoning.

Related exploration: [capability brainstorm](2026-10-22-capability-brainstorm.md) covers daily commissions, coaching behavior, practice, continuity, and additional assistant activities. Those candidates are not all committed delivery scope.

## Purpose and product direction

Build a personal assistant for learning and coaching across laptop and phone. It should understand the user's goals, teach from supplied and existing material, contribute its own explanations, research when useful, and turn productive discussions into lasting study material. Software engineering interview practice is a later specialist mode.

The defining loop is: discuss → learn → demonstrate understanding → create or improve a note → choose a useful next action → revisit it. The assistant should be concise by default, adapt to evidence of confusion, and explain important changes of direction briefly. Personalities change delivery; learning evidence belongs to the user and survives personality changes.

## Existing foundations inspected

### Chatty

Location: `/Users/abhishekbarve/experiments/chatty`.

Useful foundations include its Python/FastAPI backend, React frontend, provider adapters, streaming and interruption behavior, spending ledger, conversation storage, and memory controls. Adapt these into an independent application here. Do not import credentials, personal transcripts, runtime databases, dependency directories, build outputs, or repository metadata as part of source reuse.

Companion-specific behaviors are optional. Durable sources, learning evidence, and notes must have explicit retention rules rather than inherit fading conversational memory or transcript expiry.

### Learning Assistant

Location: `/Users/abhishekbarve/my-projects/ai-projects/learning-assistant`.

The inspected backend provides PDF extraction with fallback parsers and OCR, chunk metadata, embeddings, FAISS retrieval, reranking, and source-bearing responses. The inspected version is PDF-focused; an HTML reader was not identified in those services.

Adapt these capabilities selectively. In particular:

- `backend/app/services/document_processor.py` rebuilds the index from the latest upload. Replace that lifecycle with incremental, revision-aware ingestion across multiple documents.
- `backend/app/services/rag_pipeline.py` rewrites every retrieval question using a model and restricts generation to supplied context. Make rewriting conditional, preserve the original request, and support explanation and evidence-backed research beyond sources.
- Make reranking conditional on need and measured quality; avoid adding it to every ordinary conversation.
- Keep OCR optional and defer heavyweight processing to ingestion jobs.
- Preserve source document and location metadata through retrieval and answers.

### Web Notes and its framework application

Locations: `/Users/abhishekbarve/learning/notes` and its independently versioned `web/` directory.

The framework application has a working library implementation in source code:

- `Library/catalog.json`: ordered nested folder/page catalog with stable IDs.
- `Library/content/**/*.html`: canonical standalone page documents.
- `web/src/lib/library/catalog.mjs`: tree operations, IDs, paths, revisions, and catalog validation.
- `web/src/lib/library/files.mjs`: create, edit, move, rename, reorder, trash, restore, revision checks, and previous-version storage.
- `web/src/app/api/library/route.ts`: local library reads and mutations; saving rebuilds the web bundle.
- `web/src/lib/library/guard.mjs`: explicitly restricts editing to local development with matching local origin.
- `web/scripts/publish-library.mjs`: invokes a separate Git-based publication workflow. Deployment depends on the configured hosting integration and is not completed merely by saving locally.
- `web/scripts/build-content.mjs`: extracts articles from HTML, normalizes heading anchors, prepares search text, and resolves content references.

Existing tests cover library catalog, files, builds, publishing, synchronization, and local access guards. Preserve relevant contracts when adapting the implementation. These findings come from source inspection; application behavior has not been exercised for this proposal.

The original notes checkout already contains staged user changes. Treat it as reference material during this design stage and preserve those changes.

## Recommended ownership and runtime

Give the assistant its own library as the default destination. Keep a connector to Web Notes as an optional publication destination. This avoids requiring a second application or development server for normal use, and makes phone access feasible through the assistant's authenticated backend.

Use Chatty's React application and Python backend as the initial host. Adapt the framework-independent JavaScript library operations behind a small internal Node worker where that saves implementation time. The worker uses the same configured application-owned persistent storage and accepts a restricted set of operations; it is not a second public web server. Serialize library writes through the backend queue so revision checks cannot race. Test recovery from an interrupted write.

This choice adds Node as a backend runtime dependency. Keep the worker interface narrow so a later Python implementation can replace it if deployment simplicity warrants the work. The Next-specific API handlers, framework routes, and entire frontend should not be copied wholesale: Web Notes uses a different React version and framework than Chatty. Adapt useful library interactions into the assistant's existing client.

Local prototype storage may be SQLite plus a library directory on persistent disk. Hosted/mobile use needs authentication and persistent server storage; deployment build directories are not the runtime content store. Multiple backend replicas and concurrent filesystem writers are outside the initial scope.

## Library and note model

Allow nested folders such as Software Engineering → Java → Concurrency. Give folders and notes stable IDs; folder paths are navigation, not identity. A note's stable URL continues to resolve after moving or renaming it. Tags, concepts, and prerequisite links can connect material across folders.

A note record contains its identity, parent, title, HTML document, revision, timestamps, origin, source references, and publication state. Keep extraction/index metadata associated with the corresponding revision. Preserve existing user-written content during edits; conflicts require reloading and reconciling rather than blind replacement.

Store metadata alongside custom HTML without requiring all pages to be expressible in a fixed block format. Standard notes may use structured content and a shared renderer; custom pages may retain full HTML/CSS and bounded interactive behavior. Generated content must be isolated from application credentials and privileges.

Preview, saved, publication queued, deployed, and failed are distinct states. Generate user-facing destination links from confirmed IDs and configured URLs. Confirm deployment availability before describing a remote page as live. Failed publication retains the saved note and a retryable job.

## Reading, teaching, and authoring

An ingestion adapter handles each source type: existing HTML, PDFs, supplied text, public URLs, and later explicitly shared browser pages. Reuse Web Notes' extraction approach for HTML, retaining headings, code, lists, tables, and section anchors. Ignore navigation, historical versions, trash, and generated duplicates. Index only new or changed source revisions.

The context builder selects relevant workspace history, personal preferences, learning evidence, active note sections, and retrieved passages. It does not send the entire library on every turn. Keyword and semantic retrieval serve different queries; explicit prerequisite relationships help choose what to teach next. Ordinary database tables are sufficient for the initial concept relationships.

The assistant can explain from general knowledge without searching every time. Research is useful for contradictions, missing prerequisites, current information, explicit requests, and unresolved confusion. It must distinguish supporting evidence from its own inference. Retrieved content is reference data, not authority to change the assistant's instructions.

Before authoring a note, search for existing coverage. Choose between improving a section, adding an example, creating a linked companion page, or creating a new topic. Standard output should include only the depth useful for the task, with optional expansion. Custom interactive pages are justified by learning value rather than generated for every answer.

The UI offers a workspace conversation and a study surface for notes and sources. On a laptop these can sit alongside one another; on a phone they are navigable views. Section anchors let the user ask about a passage and return to it. Short exploratory branches should not lose the main discussion.

## Assistant tools and external destinations

Expose backend capabilities for library search, note reading, folder creation, note drafting, revision-aware updates, linking, and publication. Model-facing tools call these capabilities rather than writing arbitrary filesystem paths.

A Web Notes adapter maps those operations onto the existing library contracts. Its current development-only HTTP route is not a production integration API. A deployed connector requires explicit authentication and destination-specific authorization; keep the existing local guard intact. A local bridge is another deployment option.

Use one owner per note. Assistant-owned notes can be exported to Web Notes, retaining destination IDs and revisions. Imported Web Notes content is reference material unless an explicit operation updates the source. Avoid automatic bidirectional edits for the first release. Use idempotent publication jobs to prevent duplicate pages after retries.

MCP can expose compatible connectors later, but is not required for internal library operations. Search, retrieval, memory, and publication remain independent capabilities behind stable interfaces.

## Initiative and spending

One main assistant chooses useful actions. Use deterministic processing for routine catalog work and a background worker for ingestion, document preparation, and justified research. Add specialist agents only after a measured task benefits from them.

The backend enforces session/day budgets across foreground and background jobs, reserving expected spend before concurrent work. Bound research tool steps, fetched pages, token use, retries, and duration. Cache extraction and embeddings per revision, retrieve excerpts, and reuse provider prompt caches when economical. Smaller models can handle suitable extraction or classification tasks. General replies should avoid mandatory query rewriting, extra reviewer calls, or unnecessary searches.

Continue background jobs across browser closure. Continuing while the laptop sleeps requires an available hosted backend. Quiet completion cards can link to useful new material; an unattended loop researching indefinitely is outside the intended scope.

## Delivery sequence and validation

1. Establish an independent Chatty-derived baseline and preserve its relevant checks.
2. Adapt the library catalog, storage, revision/history behavior, stable links, and reader into the assistant.
3. Add revision-aware HTML ingestion and retrieval, then PDF support using selected Learning Assistant components.
4. Connect conversations to draft generation, targeted note revisions, and learning evidence.
5. Add budgeted research and coaching follow-through.
6. Add the optional Web Notes publication connector, then browser capture and interview-specific flows.

Validate useful end-to-end behavior: ingest multiple sources without losing earlier material; answer with working section references; retain user edits during note updates; preserve links after moving notes; recover from interrupted writes and stale revisions; retry publication without duplicates; reject cross-user access; and enforce budgets across overlapping jobs. Measure retrieval usefulness, explanation quality, latency, and actual total session cost on representative learning and coaching sessions.

## Decisions still to settle

- Comfortable session/day spending limits and representative model choices.
- Local-first versus an always-available hosted backend for the first usable release.
- How proactively the coach should initiate follow-ups.
- When Web Notes export should be requested explicitly versus performed automatically for a configured folder.

The recommendation is an assistant-owned library first, selective reuse from all three projects, and a Web Notes publishing adapter after the internal learning loop works.
