# Notes workspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Provide a dedicated, recoverable source/topic-to-web-article workflow using the existing notes engine.

**Architecture:** Store preparation in existing durable jobs; a bounded preparation handler gathers optional research and produces a structured editorial brief. Generation validates that brief and source revisions, then queues the existing engine. A lazy-loaded Notes route uses shared controls, source ingestion, job polling and canonical Library links.

**Tech Stack:** Python/FastAPI/SQLite/Pydantic; React/TypeScript/Vitest; existing model and research ports.

**Spec:** `docs/superpowers/specs/2026-11-05-notes-workspace-design.md`.

**Status (6 November 2026):** implemented and independently reviewed. All three review
findings were fixed with regression coverage. Full backend: 1,408 passed, 2 skipped.
Frontend: 731 passed; production build and changed-file lint passed. See
`docs/release/2026-11-06-notes-workspace.md` for browser evidence, decisions and live-model limits.

## Global Constraints

- No provider/search/import/generation calls on reads, page load or polling.
- Preparation: one search, at most three fetched pages, eight total sources, three clarification questions.
- Preserve owner-written notes, existing entry points, spending limits and inert HTML reader.
- Explicit mutation commands with stable request IDs; refresh only reads saved jobs.
- Verify source revisions before generation and atomically at publication.
- Use existing tokens, typography, native controls and 44px targets; preserve phone navigation.

## Review Focus

1. A lost response or remount must not create a second paid request (Tasks 1, 3).
2. A changed/deleted/cross-owner source or plan must not publish an article (Tasks 1, 2).
3. Research off/unavailable or all pages failing must leave useful inputs and an honest error (Tasks 1, 3).
4. Optional questions and recommended defaults must generate with the actual chosen approach (Tasks 1–3).
5. Navigation/workspace changes and another tab must not mix drafts or late responses (Task 3).

### Task 1: Durable preparation and generation contracts

**Files:** Create `src/assistant/notes/workspace.py`, `src/assistant/notes/workspace_schema.py`, `src/assistant/agent/prompts/notes_brief.md`, `tests/test_notes_workspace.py`. Modify `notes/routes.py`, `agent/policies.py`, `app.py`, `features.py`.

**Interfaces:** `NotesWorkspace(db, clock, jobs, notes).prepare(ctx, workspace_id, source_ids, prompt, research, request_id) -> Job`; `.generate(ctx, workspace_id, preparation_id, approach_id, answers, instructions, length, request_id) -> Job`. POST `/workspaces/{workspace_id}/notes/prepare` and `/notes/generate` return `{job}`. `notes_prepare` result contains `brief`, `source_ids`, `source_revisions`, `research` and inspection coverage. `brief` contains title, summary, prerequisites, gaps, approaches, recommended_approach, questions; approaches have id/label/reason/outline; questions have id/question/reason/recommendation/options. Bind configured research ports both in the app and standalone worker.

- [x] Write and run failing preparation tests: source fallback, model questions, topic research with partial failure, research-off, no readable sources, source owner checks and repeat request identity.
- [x] Implement bounded research and validated structured preparation, with cancellation checks and honest demo behavior.
- [x] Write and run failing generation tests: reject wrong workspace/owner, unknown approach/answer key, stale source and non-preparation jobs; accept omitted answers with recommendations; queue once per request.
- [x] Implement generation from the stored preparation and recorded choices. Verify with `uv run pytest -q tests/test_notes_workspace.py tests/test_notes_engine.py tests/test_research.py tests/test_web_research.py`.

### Task 2: Adaptive article writing and publication guards

**Files:** Modify `notes/service.py`, `notes/engine.py`, `notes/spec.py`, `agent/prompts/notes_{compose,outline,section,finish}.md`; extend `tests/test_notes_workspace.py` and `tests/test_notes_engine.py`.

**Interfaces:** Extend `NotesService.make` with optional `editorial_brief: dict | None` and `source_revisions: dict[str,str] | None`. Article mode passes `adaptive=True` to block validation and permits optional learning-tail arrays. `engine.write` carries the brief and bounded original excerpts into composing/section writing. Publication validates supplied snapshots in its transaction.

- [x] Write and run failing tests for article sections without quizzes, empty optional learning tails, original-passage context, briefing choices reaching the writer and source changes between dispatch and publication.
- [x] Implement adaptive mode with legacy defaults preserved, contextual original passages, and atomic source guards.
- [x] Run `uv run pytest -q tests/test_notes_engine.py tests/test_notes_workspace.py tests/test_notes_forms.py tests/test_note_learning_overlays.py` and lint changed Python files.

### Task 3: Dedicated Notes route and recoverable guided UI

**Files:** Create `web/src/features/notes/{NotesView,NotesFlow,NotesIntake}.tsx`, `notes.css`, `useNotesFlow.ts`, `__tests__/NotesFlow.test.tsx`, and `web/src/api/notesWorkspace.ts`. Modify `router.ts`, `features/workspaces/WorkspaceShell.tsx`, `api/fake.ts`, `router.test.ts`, `DESIGN.md`.

**Interfaces:** `NotesView({data: ShellData})` owns workspace selection; keyed `NotesFlow({workspaceId})` owns a locally persisted draft and sealed mutation receipt. API exports prepare/generate/read-job helpers using `{replay:false}`. Intake uses existing file/text/URL source APIs. Every completed source import is recorded before preparation; pending imports retain exact receipt and cannot be resubmitted with a different payload. `NotesFlow` shows preparation, optional questions/approaches and generation status plus canonical article link.

- [x] Write and run failing tests for Notes navigation, source selection, optional clarification/defaults, topic research opt-in, chosen approach/answers, mutation reconciliation after lost response and remount, cancellation, source failure retention, workspace scoping and competing-tab receipt guards.
- [x] Implement lazy route, intake, guided preparation and saved-article status. Reuse existing tokens/components; document the added navigation and behavior.
- [x] Run `npm --prefix web run typecheck`, focused Vitest tests, then the frontend suite and production build. Run backend focused suites and lint. Inspect desktop/phone rendered states and one complete source-to-article interaction, recording unavailable tooling honestly.

## Execution

Owner requested building in this chat; execute inline after the independent planning review. Do not require another permission round for the authorized implementation. Keep an execution ledger and finish with an independent code review and appropriate checks. Do not push, merge, publish, or run paid live evaluations.
