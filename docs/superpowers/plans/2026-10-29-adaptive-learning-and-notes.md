# Adaptive Learning and Personal Notes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status (31 October 2026):** owner-approved implementation is saved on `codex/companion-evolution`; new capabilities remain default-off. A1 baseline and A2–A5 backend foundations are implemented. A6 native controls and recorded contracts are implemented, with focused recovery tests and browser samples at 360/768/1440. A7 synthetic whole-loop tests and the full regression suite pass. Human teaching assessment, exhaustive browser combinations and owner enablement remain separate acceptance gates.

The [delivery evidence](../../release/2026-10-31-companion-delivery-evidence.md) and [correction report](../../release/2026-10-31-companion-fix-wave.md) govern current completion claims. Historical checklist steps that combine implementation with an unperformed acceptance check remain unchecked; they must not be read as a claim that the implemented files are still proposals.

**Goal:** Make stuck help, varied activities, reduced assistance, and personalized reading one resumable learning experience with honest evidence.

**Architecture:** Extend existing learning, maps and notes services. Keep existing attempts/feedback as the record of work; add activity events and assistance context, native note overlays, and a small stuck workflow. Reuse the existing worker, model policies and usage reservations.

**Tech Stack:** Python 3.12+, FastAPI, SQLite, Pydantic, pytest; React 18, TypeScript, Vitest, existing UI primitives.

**Spec:** `docs/superpowers/specs/2026-10-29-learning-companion-evolution-design.md`, especially §§4–6 and 9–10.

## Global Constraints

- No provider calls on reads, rendering, refresh, scene stepping, or deterministic mission choices.
- Existing `EvidenceType` is unchanged: this is additional context, not a replacement or client-selectable proof type.
- Legacy checks stay visible as `unknown` and are never backfilled as independent.
- No forced quiz after every ordinary answer.
- Every new table must be classified in `lifecycle/tables.py`; workspace deletion, source invalidation, export and restore are part of each task, not a later cleanup.
- Preserve user-written notes, stable IDs, exports, backup/restore, owner/workspace boundaries, hint policies, and the existing Answer mode.
- Proposed migration reservations: 1220 shared activity/evidence; 1230 stuck episodes; 1240 overlay/anchor records. Recheck collisions before execution; never renumber a shipped step.

## Review Focus

1. A correct answer after a reveal or model leakage must not become independent evidence (tasks A2/A3/A6).
2. A retried or stale submission must not create duplicate attempts, feedback or charges (A2/A3/A4).
3. A note revision change or deleted source must not move or preserve stale personal teaching text (A5).
4. A topic with no recall item/misconception and an unavailable model must still offer an honest usable activity path (A3/A4).
5. Memory corrections and personal-role boundaries must hold on the very next packed turn (A1/A6; foundational fixes before C).

## File structure and integration

Existing integration points: `learning/{models,service,exercises,routes}.py`, `maps/{learn,service,tools}.py`, `notes/{service,engine,render,spec}.py`, `agent/{tools,context,policies}.py`, `app.py`, `features.py`, `lifecycle/{tables,deletion}.py`.

New responsibilities: `learning/activity_models.py` (strict public/private schemas), `learning/activities.py` (run/events), `learning/evidence.py` (attempt context and summaries), `learning/assistance.py` (no-call next-help suggestions), `learning/activity_jobs.py` (generated activities/rubric grading), `learning/stuck.py`, `learning/companion_routes.py`; `notes/{anchors,overlays}.py`. Add focused feature API and renderer files rather than expanding the already large shared contracts file unnecessarily.

Every feature uses its existing app service composition pattern. No parallel database or direct provider SDK call. Public routes described below are relative to `/api`; mutation bodies forbid unknown fields.

### Task 1: A1. Freeze evaluation cases and capture the existing baseline

**Files:** Create `evals/companion/README.md`, `evals/companion/scenarios.json`, `tests/test_companion_scenarios.py`, `docs/release/2026-10-29-companion-baseline.md`. Modify `evals/v1/run.py` only when later cases require multi-turn observation; do not build a second live-spending runner.

**Interfaces:** `scenarios.json` contains version 1 and 12 records with `id`, `area`, `setup`, `turns`, `mechanical_checks`, `human_questions`. Two records each for stuck, assistance, notes, visual/missions, memory, personal coaching. Mark new-feature cases `not_available` in the baseline; retain them for comparison.

- [x] Write `test_scenario_set_covers_six_areas_and_separates_human_judgments` and a failing mechanical test for existing Learn checks lacking answer/assistance links. Assert old records are insufficient evidence, rather than asserting source code structure.
- [x] Run `uv run pytest -q tests/test_companion_scenarios.py` and confirm the intended missing behavior fails.
- [x] Add the frozen synthetic cases and baseline report: existing pass/fail/not-available, commands, provider mode, data provenance and date. Use throwaway DBs; no personal data or credentials. For existing behavior run `uv run python -m evals.v1.run --demo --feel` and `uv run python -m assistant notes-check` if supported by installed dependencies; record unavailable checks honestly.
- [x] Add a next-turn memory correction scenario. If it reproduces stale derived context, fix it before A6 by using the correction invalidation implementation specified in C1, and record the dependency as completed there too.
- [x] Re-run the focused checks, review the baseline, and commit only the baseline/evaluation changes. Live evaluation remains a separate owner-capped step.

### Task 2: A2. Shared activity persistence and conservative attempt context

**Files:** Create `learning/activity_models.py`, `learning/activities.py`, `learning/evidence.py`, `tests/test_learning_activity_evidence.py`. Modify `config.py`, `core/migrations.py`, `learning/service.py`, `maps/service.py`, `lifecycle/{tables,deletion}.py`, `tests/{test_maps,test_data_lifecycle}.py`.

**Consumes:** `AttemptInput`, `AttemptResult`, transaction-level `insert_attempt`/`insert_feedback`, `apply_once`, `OwnerContext` and owner/workspace guards.

**Produces:** `SubmissionContext` and `LearningEvidence.record_submission(ctx, workspace_id, attempt, context, request_id) -> AttemptResult`; `summary(ctx, topic_id) -> dict` as specified in §4. `ActivitySpec` is a discriminated Pydantic union with `version=1`, `kind`, optional `topic_id`, prompt, public response definition, private evaluator, source refs, reviewed task-family/variant metadata. `ActivityAction` variants are `hint`, `reveal`, `submit`, `pause`, `resume`; submit value is typed by the spec. `ActivityService.create/get/act` signatures are fixed in §5.

**Persistence:** run fields include ID, owner/workspace/topic/thread, optional Learn session/checkpoint IDs, immutable spec version/private spec JSON, state (`ready|active|submitted|paused|ended`), revision (integer starting 1), timestamps. Events contain run, owner/workspace, sequence, action, payload and timestamp; unique `(run_id, sequence)`. Context is keyed by attempt ID. Add `learning_task_exposures`, keyed by owner and canonical reviewed family/version/variant plus answer-content fingerprint, to carry exposure across runs and days; classify/export it. Generated unreviewed lineage cannot prove novelty. Request receipts own deduplication. A single transaction writes submission/event/attempt/context/receipt; model feedback is a subsequent linked job and remains pending until it finishes.

- [ ] Write tests `test_hint_and_solution_exposure_never_count_as_independent`, `test_reveal_then_new_run_next_day_keeps_exposure`, `test_legacy_right_check_is_unknown`, `test_disputed_and_self_graded_reviews_do_not_promote`, `test_retry_has_one_attempt`, `test_two_owners_cannot_attach_each_others_topics`, and `test_delayed_requires_separate_attempt_after_24_hours`.
- [ ] Run `uv run pytest -q tests/test_learning_activity_evidence.py` and confirm missing-service failures.
- [x] Implement persistence, strict scope/reference validation, public serialization that omits evaluator data, internal assessment assignment and derived summaries. Require reviewed family/variant metadata for a different-task claim. New unsupported evidence stays unknown. Preserve owner topic status; update computed map strength logic so legacy right checks/partial or hinted recall cannot imply independent ability. Add the design's three default-false capability settings and authenticated capability-read contract; reject visual-enabled/learning-disabled configuration. Existing memory correctness fixes are never gated.
- [ ] Run the focused suite plus `uv run pytest -q tests/test_maps.py tests/test_data_lifecycle.py`. Include migration of a populated old DB, export/restore, source deletion and workspace cascade in the new test file. Confirm no deadlock/nested transactions.
- [ ] Review and commit this independently useful evidence foundation.

### Task 3: A3. Validated activity palette, grading, and APIs

**Files:** Create `learning/activity_jobs.py`, `learning/companion_routes.py`, `agent/prompts/activity.md`, `agent/prompts/activity_grade.md`, `tests/test_learning_activities.py`, `tests/fixtures/companion/activities.json`. Modify `agent/policies.py`, `app.py`, `features.py`, existing `learning/exercises.py` only for compatibility adapters.

**Consumes:** A2 models/services and existing queued policy/usage paths. `ActivitySpec` supports choose/order/predict/spot_mistake/explain/compare/complete_diagram/teach_back. Deterministic checked fixtures are distinct from model-rubric tasks.

**Produces:** `POST /learning/activities` with workspace, optional topic/target, format and request ID queues generation or instantiates an authored fixture; `GET /learning/activities/{id}`; `POST /learning/activities/{id}/actions` with action, expected revision and request ID. `ActivityService.request(ctx, workspace_id, kind, request_id, *, topic_id=None, target_kind=None, target_id=None) -> dict` returns run/job state. Job handlers populate private specs only after validation and stale-source checks. Existing exercise URLs and formats retain their behavior; new typed activities are not passed into legacy free-text graders.

- [ ] Write tests for valid fixture grading, malformed order keys, ambiguous choices, answer leakage in public payloads, fake citations, unsupported factual keys, invalid diagrams, no-model fallback, replayed hint/submit, and no model dispatch on GET.
- [ ] Run `uv run pytest -q tests/test_learning_activities.py` and confirm intended failures.
- [x] Implement the eight typed activities, reviewed fixtures in software/general-concept/work-communication subjects, one generation repair attempt, model-rubric validation quoting the actual answer, and explicit pending/unavailable feedback. A generated numeric/choice/order key is not deterministic proof until checked against an authored validator; otherwise use model-rubric assessment. Empty model configuration offers reviewed fixtures or teach-back self-review without inventing grades.
- [x] Register routes/jobs and run `uv run pytest -q tests/test_learning_activities.py tests/test_exercises.py tests/test_role_tools.py tests/test_features.py`.
- [ ] Commit the reviewed activity service/API; leave UI capability off until A6 passes.

### Task 4: A4. Bounded stuck help and linked Learn checks

**Files:** Create `learning/stuck.py`, `learning/assistance.py`, `tests/test_stuck_help.py`, `tests/test_assistance_planner.py`. Modify `learning/companion_routes.py`, `maps/{learn,tools}.py`, `agent/{tools,context}.py`, `tests/test_maps.py`, `lifecycle/{tables,deletion}.py`.

**Consumes:** A2/A3; existing `LearnService.start/for_thread/end/finish_step/context_block`. **Produces:** `StuckService.start/choose/finish` as in §5; add `get(ctx, episode_id) -> dict`. `AssistancePlanner.suggest(ctx, topic_id) -> dict` follows the conservative rules in design §4.2 and uses existing due-review scheduling. APIs `POST /learning/stuck`, `GET /learning/stuck/{id}`, `POST /learning/stuck/{id}/intervention`, `POST /learning/stuck/{id}/outcome`, `GET /map-nodes/{id}/assistance`. Persist episode thread/topic, proposed/confirmed reason, intervention history, return step, outcome, revision and timestamps. Suggestions never mutate the user's chosen help level or generate work on GET.

Extend `LearnService.finish_step` with keyword-only `activity_run_id: str | None = None`, `checkpoint_id: str | None = None`, `expected_revision: int | None = None`, `request_id: str | None = None`; compatibility calls without these may advance the old flow but cannot create verified evidence. Add a nullable unique attempt link on new Learn checks, and idempotent revision-aware path for new callers. Allocate a fresh checkpoint when entering check, including after re-explanation. Validate owner/workspace/thread/session/checkpoint binding; one attempt can complete one checkpoint, except exact replay. Checked outcome comes from persisted feedback, not tool-provided `right`. Pending feedback does not complete an assessed check; late callbacks after re-explanation are rejected.

- [ ] Write tests for unknown reason, owner correction, cross-thread mismatch, two unsuccessful interventions, preserving return point, pause, absent prerequisite topic, hint-aware check, duplicate step call, result pending, wrong-session attempt, reused attempt, and stale checkpoint callback.
- [ ] Write selector tests for guided success offering a reviewed independent variant, wrong/partial offering help, independent success suggesting a later revisit, missing reviewed variant remaining unverified, and owner override/no forced quiz; run `uv run pytest -q tests/test_assistance_planner.py` before implementation.
- [ ] Run `uv run pytest -q tests/test_stuck_help.py tests/test_maps.py` and confirm intended failures.
- [x] Implement bounded episodes and AssistancePlanner; choose one small question/action and keep explanation failure attributed to the intervention rather than user personality. Add `practice` actions `start_stuck`, `stuck_intervention`, `stuck_outcome`, `request_activity`, `activity_state`, `activity_action` to existing grouped dispatch with role checks. `diagram` becomes an explicit unavailable choice until B is enabled, with new-example fallback. Display the suggested next help level and reason in A6 without automatically switching the activity.
- [ ] Re-run focused tests plus scope/tool tests. Explicitly test that interviewer/mentor cannot enter learning activity tools by passing a grouped action not advertised to them.
- [ ] Commit the stuck/Learn integration.

### Task 5: A5. Revision-addressed overlays and no-call skim content

**Files:** Create `notes/anchors.py`, `notes/overlays.py`, `tests/test_note_learning_overlays.py`. Modify `notes/{service,engine,render,routes}.py`, `core/migrations.py`, `lifecycle/{tables,deletion}.py`, `tests/test_notes_engine.py`.

**Consumes:** immutable note revisions, `NotesService.build` (currently latest only), existing structured specs, source/learning refs and review anchoring patterns. **Produces:** `OverlayService.propose/list/decide` and `NoteOverlayInput` in §6; `NotesService.build_for_revision(ctx, note_id, revision_id) -> dict | None`, `OverlayService.skim(ctx, note_id, revision_id) -> dict`. Persist `note_revision_manifests` with complete revision segment/anchor coverage and `complete` flag. Current append jobs store only the latest addition's spec; compose a manifest retaining/namespacing earlier immutable segments, or explicitly mark it incomplete. Backfill only definitively matched content; incomplete/manual-edited pages get checked section/whole-revision fallback and no invented full-page summary. Existing positional `s-1` anchors are valid only within that exact revision, not semantic IDs across versions.

APIs: `GET /notes/{id}/learning-overlays?revision_id=...`, `POST` same path for proposals, `POST /note-learning-overlays/{id}/{accept|dismiss}`, `GET /notes/{id}/skim?revision_id=...`. Private personal Me content is forbidden in overlay inputs even when personal learning-context sharing is enabled; overlays here are learning-only.

- [ ] Write tests for two revisions with reordered sections, two appended additions with unique anchor namespaces, manual HTML edits, incomplete manifests, missing structured build, ambiguous anchors, cross-workspace refs, no-call skim toggles, deleted supporting attempt/source, overlay accept replay, note trash and export/restore.
- [ ] Run `uv run pytest -q tests/test_note_learning_overlays.py` and confirm intended failures.
- [x] Implement exact revision/build addressing, checked anchors or whole-revision fallback, proposed/accepted/dismissed/unavailable states, provenance invalidation and optional native skim data. Do not change owner-authored note HTML or sandbox permissions. Skim answer exposure must be recorded before it can later count toward the same checked activity.
- [ ] Run focused tests plus `tests/test_notes_engine.py tests/test_notes_forms.py tests/test_note_review.py tests/test_data_lifecycle.py`.
- [ ] Commit backend note overlays and skim data.

### Task 6: A6. Conversation activities, notes panels, and recorded API contract

**Files:** Create `web/src/api/learningActivities.ts`, `web/src/api/fakeLearningActivities.ts`, `web/src/features/learning/ActivityPanel.tsx`, `StuckPanel.tsx`, `web/src/features/library/NoteLearningPanel.tsx`, focused tests beside them, `scripts/export-companion-contract.py`, `web/src/api/__fixtures__/companion-contract.json`, `web/src/api/SyncedCompanionContracts.test.tsx`. Modify `ConversationView.tsx`, `features/maps/LearnModeBar.tsx`, `NoteReader.tsx`, `api/fake.ts`, `app.py` and `DESIGN.md` as needed for composition.

**Consumes:** A3/A4/A5 public response contracts. **Produces:** small inline/collapsible activity and stuck controls, native note companion panel, server-confirmed progress, stable request IDs retained through uncertain sends, and real-backend fixture parity. Keep UI callbacks and API models in the feature directory; do not duplicate private evaluator fields in TypeScript.

- [ ] Use applicable design/UI skills before creation; keep existing themes, layout and composer. Write tests for keyboard order/diagram operations, hint/reveal exposure, pending feedback, failed save retaining input, stale-thread replies, conflict reload, no forced activity in Answer mode, skim without another call, and exact earlier revision overlays.
- [ ] Run focused Vitest files and confirm missing behavior fails.
- [x] Implement all activity renderers, typed fallback controls, stuck selection/outcome, note skim/overlay acceptance and explicit unavailable/capped notices. Expand from the current UI; do not add a new top-level product shell. Export contract fixtures using a temporary backend and scripted model only.
- [ ] Run `npm --prefix web run typecheck` and `npm --prefix web test -- --run` with the new files; verify real browser 360/768/1440 widths, keyboard, dark/light and reduced motion. Retain existing iframe sandbox="".
- [ ] Commit and document browser evidence; absent browser verification remains outstanding rather than silently passed.

### Task 7: A7. Whole-loop evaluation and release gate

**Files:** Create `docs/release/2026-10-29-companion-learning-evidence.md`, focused synthetic eval cases under existing `evals/feel/cases/companion-*.toml`, `tests/test_companion_learning_flow.py`. Modify `evals/v1/run.py` only to support explicit observed multi-turn/feature actions while retaining its existing aggregate live cap.

**Produces:** a demonstrable stuck → activity → feedback → overlay → return sequence, and separate reports for mechanical correctness and human judgments.

- [x] Write an end-to-end API test asserting one persisted answer, correct help classification, cited feedback, exact-revision overlay and next-session summary; include budget refusal, source deletion while a job runs and no-model recovery. Explicitly cover guided success → offered fresh reviewed variant → owner override or independent attempt → later revisit, so reduced assistance delivers behavior beyond evidence labels.
- [ ] Run it, implement any integration fixes, and re-run `uv run pytest -q`, `uv run ruff check src tests evals scripts`, `npm --prefix web run typecheck`, `npm --prefix web test -- --run`, `npm --prefix web run build`, and `uv run python scripts/backup-drill.py`.
- [ ] Run the frozen synthetic demo evaluation and browser flow. Report failures/skips separately; update baseline comparison without changing frozen inputs to make results look better.
- [ ] Only after a numeric provider budget is explicitly authorized, run a bounded live sample through the existing runner; review explanation usefulness, actual answers, leaked solutions, grading and actual charged/held amounts. A human must assess teaching quality; no live run means that gate stays open.
- [ ] Independent implementation review, fix required findings, then owner acceptance before enabling new default behavior. Commit release evidence and update README/roadmap with the actual outcome, never the plan's promises.

## Handoff

Shared dependencies for B: A2 evidence, A3 activity interfaces, A4 tool/lesson integration. C can reuse A2 but remains personal-scope isolated. New schemas/defaults must match the design; materially different contracts return for review. Planning approval is not publishing, deployment, API-spend, or original-app modification permission.
