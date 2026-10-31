# Visual Tutoring and Missions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status (31 October 2026):** owner-approved implementation is saved on `codex/companion-evolution`; new capabilities remain default-off. B1 board persistence, B2 native drawing/text controls, B3 three reviewed authored missions and B4 native mission controls are implemented. B5 synthetic restart/exposure/no-call and backup flows pass. The browser completed all three mission families, sampled required widths and measured local stepping on a maximum-size scene. Every theme/device combination and live teaching cost/usefulness remain uncertified.

The [delivery evidence](../../release/2026-10-31-companion-delivery-evidence.md) and [correction report](../../release/2026-10-31-companion-fix-wave.md) govern current completion claims. Historical checklist steps that combine implementation with an unperformed acceptance check remain unchecked; they must not be read as a claim that the implemented files are still proposals.

**Goal:** Add resumable step-by-step drawing and three learning missions whose interactions are rendered and evaluated locally where possible.

**Architecture:** Use structured scene data and authored mission state machines, integrated with existing lessons, activity submissions and deterministic labs. The model may propose a validated scene or explain feedback; it never supplies executable drawing/mission code. The current note sandbox remains unchanged.

**Tech Stack:** Existing Python/FastAPI/SQLite stack; React 18, TypeScript, native SVG and existing controls. No additional service or generated image dependency.

**Spec:** `docs/superpowers/specs/2026-10-29-learning-companion-evolution-design.md`, §§4, 7, 9–10; [plan A](2026-10-29-adaptive-learning-and-notes.md).

## Global Constraints

- No provider calls on reads, rendering, refresh, scene stepping, or deterministic mission choices.
- Independent means no recorded hint/example/solution exposure in that activity or a prior run of the same canonical task variant before submission; it does not prove absence of outside help.
- Public views exclude private answer keys, rubrics that disclose the answer, future mission outcomes, and unopened teaching steps.
- No HTML, arbitrary SVG, scripts, remote assets, event-handler strings, or model-generated code.
- Preserve immutable teacher scene and separate owner marks; use local React/SVG rendering with an equivalent ordered text description.
- Proposed migrations: 1250 teaching boards, 1260 mission runs/events. Recheck before execution; classify tables in lifecycle registry and test restore/delete.

## Review Focus

1. Revealing a later step or restarting a mission cannot erase exposure and produce independent credit (B1/B3/B4).
2. Invalid/non-finite coordinates, unknown IDs or hostile labels must be rejected or safely rendered as text (B1/B2).
3. Two tabs or a late lesson callback cannot advance another checkpoint or overwrite marks (B1/B3/B4).
4. Keyboard/text alternatives must permit completion without pointer precision, color or animation (B2/B4).
5. Deterministic consequences must remain distinct from factual validity and real-world execution claims (B3/B5).

## File structure

Create `src/assistant/learning/boards/{__init__,models,service,routes}.py` and `src/assistant/learning/missions/{__init__,models,catalog,service,routes}.py`; put authored mission content in `missions/content/` as versioned JSON. Integrate via existing `app.py`, `features.py`, `agent/tools.py`, `maps/learn.py`, `learning/activities.py` and lifecycle registry. Add feature-local browser API, fake handlers and components in `web/src/features/learning/`.

### Task 1: B1. Validated scene and persisted teaching board

**Files:** New board package and `tests/test_teaching_boards.py`; modify migrations, lifecycle registry and deletion hooks.

**Consumes:** `SceneSpec` contract in design §7, A2 evidence/exposure records, A3 activity reference validation, existing receipts. **Produces:** `BoardService.create(ctx, workspace_id, thread_id, scene, request_id)`, `get(ctx, board_id)`, `act(ctx, board_id, action, expected_revision, request_id)` returning public dicts. `BoardAction` is a strict discriminated union: next/previous/restart/clear_marks; label with node ID and text; connect with from/to IDs. Mutable board revision starts at 1.

Store board ID, owner/workspace/thread/topic, immutable private scene, current step, separate owner marks, linked activity/checkpoint, revision and timestamps; events include sequence, action and payload. Public GET returns only already exposed teacher elements plus owner's marks and step count. Replaying a previously exposed step stays available, but never resets exposure.

- [ ] Write tests for bounds, NaN/infinity, duplicate IDs, nonexistent edge endpoints, script-looking labels, private future-step omission, cross-owner thread links, restart exposure, receipt replay, stale edits and workspace cascade.
- [ ] Run `uv run pytest -q tests/test_teaching_boards.py` and confirm missing implementation fails.
- [x] Implement strict validation, owner/thread guards, public projections, revision-aware mutations and atomic exposure events. No provider dependency. Reuse label/figure concepts from notes without importing arbitrary source SVG into application markup.
- [ ] Run focused tests and `tests/test_data_lifecycle.py`, including export/restore and temporary deleted-support data.
- [ ] Review and commit the board service.

### Task 2: B2. Accessible local board rendering and lesson integration

**Files:** Create `web/src/api/teachingBoards.ts`, `api/fakeTeachingBoards.ts`, `features/learning/TeachingBoard.tsx`, `TeachingBoardText.tsx`, `TeachingBoard.test.tsx`; modify activity panel, conversation integration, `agent/tools.py`, board routes, contract exporter from A6 and DESIGN.md.

**Consumes:** B1 public models and saved revisions. **Produces:** `POST /learning/boards`, `GET /learning/boards/{id}`, `POST /learning/boards/{id}/actions`; `practice` actions `open_board`, `board_state`, `board_action`. Scene generation uses existing queued policy/job accounting; authored scene fixtures work without a provider. Ongoing board reads/actions cannot trigger generation.

- [ ] Use applicable UI skills and write failing tests for next/back/restart, keyboard node labeling and connecting, text-equivalent task completion, failed save retaining draft, stale responses, no-call replay, view changes preserving composer, and reducing motion.
- [ ] Run the focused Vitest file and confirm intended failures.
- [x] Implement native SVG from validated data, explicit step controls, label/connection controls, an equivalent ordered description and save status. Debounce may batch cosmetic draft changes locally, but any reveal used for assessment is persisted before showing protected content. Do not send pen strokes or screenshots to a model. No freehand/vision claim is made for this release.
- [ ] Capture real backend fixtures; run typecheck, focused UI/API parity tests and `tests/test_teaching_boards.py`. Browser-check 360/768/1440 widths, keyboard and two themes with opposite modes; run token checks for all themes.
- [ ] Commit board integration and evidence of local stepping cost (zero dispatched model calls).

### Task 3: B3. Reviewed mission catalog and deterministic run engine

**Files:** New mission package/content, `tests/test_learning_missions.py`, `tests/fixtures/companion/mission_review.json`; modify migrations, lifecycle, A2 exposure identity and A3 ActivityService integration.

**Consumes:** A3 activity public/private split, reviewed family/variant identities, existing labs for arithmetic when applicable. **Produces:** `MissionService.start/act/get` signatures in §7; `MissionAction` types `choose`, `submit_activity`, `pause`, `resume`, `end`. Mission run state is `active|paused|completed|ended`, revision starts at 1, current checkpoint references a private catalog version. Each checkpoint's activity belongs to exactly one run/checkpoint and follows the same variant exposure lineage across retries.

Initial catalog IDs: `service-investigation`, `design-under-constraints`, `challenge-the-explanation`, version 1. Each has 3–5 checkpoints, checked references, choices with reasoned consequences, at least one unaided task opportunity and a debrief. Store catalog/version snapshot so editing catalog content cannot change an in-flight run. Content review records assumptions, factual checks and limitations; JSON validation alone cannot mark a mission reviewed.

- [ ] Write tests covering every authored branch, private future branches absent from API payloads, wrong/current checkpoint submission, another run's answer rejection, replay, pause/resume, restart with known answer, unsupported conclusions, and immutable catalog version.
- [ ] Run `uv run pytest -q tests/test_learning_missions.py` and confirm intended failures.
- [x] Implement deterministic transitions and reviewed content; delegate checkpoint answers to A3. Reuse actual computed lab results for arithmetic claims. Freeform/model judgments remain rubric observations, never execution_checked. Completion records the traversed path, linked attempts and selected next step, not a global mastery score.
- [ ] Run focused tests plus `tests/test_labs.py tests/test_learning_activity_evidence.py tests/test_data_lifecycle.py`. Add one test for delayed repeat of an exposed variant remaining assisted/known rather than independent.
- [ ] Independent content/code review, then commit mission engine and reviewed initial catalog.

### Task 4: B4. Mission UI and guided-learning entry points

**Files:** Create `web/src/api/learningMissions.ts`, `api/fakeLearningMissions.ts`, `features/learning/MissionPanel.tsx`, `MissionPanel.test.tsx`; add mission routes, app/service composition and existing practice grouped tools. Modify `features/maps/MapPanel.tsx`, activity panel and contract exporter/fixtures.

**Consumes:** B3 public run state; A6 activity renderer; topic links. **Produces:** `POST /learning/missions`, `GET /learning/missions/{id}`, `POST /learning/missions/{id}/actions`; practice actions `start_mission`, `mission_state`, `mission_action`. Entry is from a topic or explicit chat request; no mission is automatically inserted into every answer.

- [ ] Write tests for labeled flawed-answer exercise, keyboard choices and answers, displayed consequence after submission, no future branch exposure, stop/resume, server conflict, budget refusal for optional explanation, unavailable route and retained composer draft.
- [ ] Run focused tests and implement mission panel, progress and debrief using shared controls. Stopping ends the mission segment; switching to tutor preserves work and assistance history. No leaderboard, completion streak or fabricated real-world claim.
- [ ] Add real-backend/fake parity, run typecheck and focused Vitest/backend tool tests, then browser-check every mission at phone and desktop widths including reload midway.
- [ ] Commit mission UI and integration.

### Task 5: B5. Verify usefulness and operating cost

**Files:** Create `tests/test_visual_learning_flow.py`, `docs/release/2026-10-29-companion-visual-evidence.md`; extend frozen companion evaluation observations without rewriting their prompts.

- [ ] Test topic → board → prediction → mission → attempt summary → restart, including stale callback and already-revealed variant. Assert scene stepping and deterministic choices produce zero model dispatches.
- [ ] Run focused then full backend/UI/build checks as listed in plan A7; re-run backup drill only after new schema/export changes are complete. Review generated contract fixture changes.
- [x] Measure browser interaction locally on representative 12-node scenes; record environment and results. For any owner-approved capped live scene/explanation sample, record dispatch count, latency, actual/held cost and human usefulness separately. Do not extrapolate a monthly bill from an unmeasured token estimate.
- [ ] Independent implementation review and owner acceptance; keep live teaching-quality gate open if no capped live sample exists. Enable capabilities only after mechanical/browser gates pass and report limitations plainly.
- [ ] Commit evidence and actual release notes. C can follow without a handwriting or continuous multimodal feature dependency.
