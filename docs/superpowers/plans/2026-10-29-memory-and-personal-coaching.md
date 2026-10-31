# Memory and Personal Coaching Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status (31 October 2026):** owner-approved implementation is saved on `codex/companion-evolution`; new capabilities remain default-off. C1 memory correctness, C2 habit experiments, C3 bounded rehearsals with explicit quote-grounded feedback and C4 Me/Talk controls are implemented. C5 synthetic privacy/restart/backup and whole-app regression checks pass. Real-browser habit stop and rehearsal finish/cancel were checked. Human coaching evaluation and owner default enablement remain open.

The [delivery evidence](../../release/2026-10-31-companion-delivery-evidence.md) and [correction report](../../release/2026-10-31-companion-fix-wave.md) govern current completion claims. Historical checklist steps that combine implementation with an unperformed acceptance check remain unchecked; they must not be read as a claim that the implemented files are still proposals.

**Goal:** Make the assistant's memory explainable and correctable, then add chosen habit experiments and useful communication rehearsals in Me.

**Architecture:** Extend existing memory proposals/records, mentor practices and personal conversation services. Keep learning and personal records separated; use existing receipts, worker/model accounting, reminders and deletion/export. No parallel identity, chat provider, or habit reminder scheduler.

**Tech Stack:** Existing Python 3.12+/FastAPI/SQLite/Pydantic and React 18/TypeScript stack, pytest/Vitest and existing UI controls.

**Spec:** `docs/superpowers/specs/2026-10-29-learning-companion-evolution-design.md`, §§4, 8–10; [plan A](2026-10-29-adaptive-learning-and-notes.md) for shared evidence and evaluation.

## Global Constraints

- All legacy records become `legacy_unknown`; do not guess origin.
- Assistant hypotheses require confirmation.
- Correction must invalidate derived context and cached summaries before the next turn; forgetting must remove active derived text, not just hide the record in the list.
- No notification is created implicitly; owner-requested reminders use the existing scheduler, quiet hours, cap and snooze.
- A missed day creates no debt; a review offers keep/change/shrink/pause/drop.
- Nothing is sent to the real counterpart.
- Proposed migrations: 1270 memory metadata, 1280 habit experiments/check-ins, 1290 rehearsals/turns. Verify no collisions before execution; classify every table and test lifecycle.

## Review Focus

1. Identical text in personal and learning scope must not merge records or leak provenance (C1).
2. Correcting a parent memory while a summary/job is running must block stale publication and remove old text from the next turn (C1/C5).
3. Accepting a suggestion twice or retrying a reply must not create duplicate practices, chat turns or charges (C2/C3).
4. Paused/dropped habits and stop/pain/illness reports must suppress further nudges and pressure (C2/C4).
5. A rehearsal debrief must quote actual submissions and preserve requested listening mode without fabricated psychological claims (C3/C5).

## File structure and reuse

Reuse `continuity/{memory,service,routes}.py`, `agent/{context,everyday}.py`, `mentor/{service,routes}.py`, personal workspaces, existing conversations and reminders. Create `mentor/{habits,habit_models,rehearsals,rehearsal_models,coaching_routes}.py`. Frontend memory CRUD already exists in `features/settings/OwnerControls.tsx`; proposal UI is `features/memory/MemoryProposals.tsx`. Extend these rather than rebuilding them. Coaching components belong under `features/me/`, with entry points from Me and Talk.

### Task 1: C1. Memory basis, scope-aware confirmation, and next-turn invalidation

**Files:** Modify `continuity/{memory,service,routes}.py`, `agent/{context,everyday}.py`, `conversations/summaries.py`, `core/migrations.py`, `lifecycle/{tables,deletion}.py`, `web/src/api/contracts.ts`, `tests/{test_continuity,test_data_lifecycle}.py`. Create `tests/test_memory_basis.py` and `tests/test_memory_correction_context.py`.

**Consumes:** Existing `MemoryService.remember/propose/accept_proposal/edit/forget`, provenance links, `ContinuityService.context_inputs`, `ContextPacker`, request receipts. **Produces:** metadata in design §8.1 and `MemoryService.explain(ctx, record_id) -> dict`; `GET /memory/{id}/explanation`. Preserve existing string revisions on edit; do not replace them with the integer revisions used by new habit/rehearsal resources.

Add optional keyword-only basis/freshness/ref metadata to existing remember/propose paths; enforce which actor may claim owner_statement/observed_attempts. Model-provided basis alone grants no authority. Proposal acceptance copies checked refs, basis, scope and source message/thread provenance atomically; acceptance with owner-edited text becomes an owner statement and cannot silently retain unrelated observed-attempt claims.

Duplicate identity is `(owner, workspace-or-global, personal, kind, normalized_text)`. Matching text in another scope is distinct. Within a scope, merge only identical evidence metadata through idempotent receipts; a changed basis/ref set/freshness creates an explicit reviewable update proposal to that record. Accepting stronger evidence updates the same record with a new revision; it does not silently keep legacy_unknown or create duplicate active memories. Reject stale updates against a changed base revision.

- [ ] Write tests for personal/learning same text, two workspaces/global scope, accepted supporting refs, owner-edited proposal text, richer evidence proposal, stale confirmation, retries, memory-disabled behavior, expired hypothesis, inaccessible supporting refs, and legacy migration.
- [ ] Write a next-turn test with parent → derived child → cached summary: edit parent, then assert obsolete child/summary text is absent and stale running summary cannot publish. Forget should additionally remove derived active text/refs and scrub receipts that could restore it.
- [ ] Run `uv run pytest -q tests/test_memory_basis.py tests/test_memory_correction_context.py` and confirm intended failures.
- [x] Implement metadata, dedup and acceptance. Invalidation traverses registered provenance plus summaries/bookmarks that selected the record; clear/tombstone stale derived text before returning from correction. If a cache lacks record-level dependency IDs, invalidate that workspace/personal summary conservatively. Preserve edited parent text; descendants require regeneration or explicit reconfirmation and never retain old prompt text.
- [ ] Run focused tests plus existing continuity, personal-scope and lifecycle tests. Confirm correction/forget behavior through the API and actual ContextPacker, not just database state.
- [x] Commit this foundation. If A1 reproduced this failure earlier, ship C1 before A6 and mark this task complete with its evidence.

### Task 2: C2. Cue-based habit experiments and check-ins

**Files:** Create `mentor/habits.py`, `mentor/habit_models.py`, `mentor/coaching_routes.py`, `tests/test_habit_experiments.py`; modify app composition, migrations, lifecycle, `mentor/service.py` and personal context rendering only as needed.

**Consumes:** Existing personal goals/practices, owner-local clock, explicit user requests and reminders. **Produces:** `HabitInput`, `HabitReport` and `HabitService.propose/decide/check_in/transition` in §8.2; add `get(ctx, id)` and `list(ctx)` for owner/personal scope. Habit state is `proposed|active|paused|dropped|completed|dismissed`; revision starts at 1. A check-in stores outcome, note, owner-local date and experiment revision. Same request replays; separate same-day reports are allowed as explicit corrections/history rather than duplicate completion credit.

API: `POST/GET /me/habits`, `GET /me/habits/{id}`, `POST /me/habits/{id}/decision`, `/check-ins`, `/state`. Accepted revisions and updates retain audit provenance; changed action/cue/obstacle is a proposal based on the accepted revision. Creating or accepting a habit does not automatically mark a goal/action done.

- [ ] Write tests for non-personal goal rejection, active-vs-proposed separation, acceptance replay, changed-base conflict, done/smaller/skipped/blocked, pause/resume/drop, no overdue debt, owner timezone change, no implicit reminder, and deletion/export/restore.
- [ ] Run `uv run pytest -q tests/test_habit_experiments.py` and confirm expected failures.
- [x] Implement deterministic experiment/check-in lifecycle, optional links to an existing practice/action, smaller version and explicit reminder requests. If a habit has an owner-requested reminder, associate it by provenance so pause/drop suppresses that reminder until resumed; do not pause unrelated routine reminders. Resume does not create a burst of missed reminders.
- [ ] Integrate existing stop/pain/illness behavior and personal-only context, and test an unrelated learning turn receives none of this text. All check-ins remain self-report.
- [ ] Run focused tests plus `tests/test_mentor.py tests/test_personal_space.py tests/test_data_lifecycle.py`, then review and commit.

### Task 3: C3. Bounded communication rehearsals on the existing conversation pathway

**Files:** Create `mentor/rehearsals.py`, `mentor/rehearsal_models.py`, `agent/prompts/rehearsal.md`, `agent/prompts/rehearsal_debrief.md`, `tests/test_communication_rehearsals.py`. Modify coaching routes, `conversations/{service,summaries}.py`, `agent/{tools,context,everyday}.py`, continuity extraction/retrieval paths, app/features composition, existing conversation policy integration and lifecycle registry.

**Consumes:** Existing personal workspace/thread, ConversationService streaming/stop, model usage accounting, quote validation and care rules. **Produces:** `RehearsalInput`, `RehearsalService.start/reply/finish/transition` in §8.3, plus `get(ctx, id)` and `list(ctx)`. `start` binds one dedicated personal mentor thread to one rehearsal in enforced simulation mode. Record transcript IDs instead of duplicating private message text unnecessarily; transcript/event dependencies must participate in deletion/export. Turns use request ID and expected revision. `before_turn(ctx, thread)` provides preflight; `guard_start(conn, ctx, thread, requested_role)` runs inside the turn-start mutation; `record_turn(conn, ctx, turn)` links accepted/completed/stopped/failed counterpart turns through creation/completion hooks. Binding checks apply regardless of entry route or role override, with idempotent replay allowed after terminal state.

API: `POST/GET /me/rehearsals`, `GET /me/rehearsals/{id}`, `POST /me/rehearsals/{id}/replies`, `/finish`, `/state`. Reply returns `{rehearsal, turn_id}` and uses the existing turn-stream endpoint; it does not block on a second independent provider call. State is `active|paused|debriefing|finished|ended`; terminal actions may stop without a provider debrief. Six completed counterpart turns end the current segment; continuation starts a linked new segment only on owner request. New real-world memory/reflection/habit actions are available only after an explicit owner request outside simulation.

- [ ] Write tests for cross-owner threads, duplicate reply, stream cancellation, stale revision while another turn runs, provider/budget refusal preserving text, six-turn boundary, explicit continuation, stop/care behavior, quote-grounded debrief, and no external send. Add generic ConversationService.start bypass, requested-role override, finish/start race and restart recovery tests.
- [ ] Run `uv run pytest -q tests/test_communication_rehearsals.py` and confirm missing behavior fails.
- [x] Implement roleplay scenario and intensity constraints within the mentor conversation path; do not add an uncontrolled model loop. Enforce a rehearsal-only tool allowlist at both advertisement and dispatch; forced reminder/suggestion acceptance/profile/memory/reflection tool calls are rejected. Label transcript/summary data simulation and exclude it from normal memory extraction and ordinary conversation retrieval, including fallback summaries; explicit rehearsal retrieval remains available. Verify fictional "remind me tomorrow" creates no reminder or memory. Debrief has actual quote, observed behavior, optional alternative and optional experiment. No trait diagnosis, readiness percentage or predicted real counterpart behavior. Listening mode does not force a plan. Demo supplies clearly authored counterpart lines and unavailable model feedback, not fake evaluations.
- [ ] Run focused conversation/mentor/lifecycle tests and scripted scope/tool checks; verify stop doesn't require waiting for paid feedback or finishing the exercise, ordinary chat cannot bypass segment limits, and a later mentor search cannot treat fictional transcript statements as facts.
- [ ] Review and commit rehearsal backend.

### Task 4: C4. Extend existing memory controls and Me/Talk coaching entry points

**Files:** Create `web/src/api/personalCoaching.ts`, `api/fakePersonalCoaching.ts`, `features/me/HabitExperiments.tsx`, `CommunicationRehearsal.tsx` and focused tests. Modify `features/settings/OwnerControls.tsx`, `features/memory/MemoryProposals.tsx`, `features/me/{MeView,ChatView}.tsx`, existing API memory types, fake routing, contract exporter/fixture from A6 and DESIGN.md.

**Consumes:** C1–C3 public APIs and existing conversation streaming. **Produces:** memory basis/source/freshness details with existing edit/forget, small habit setup/check-in and optional rehearsal entry. No new account wizard, top-level navigation destination or second chat composer.

- [ ] Use applicable UI skills; write tests for missing legacy provenance, inaccessible refs, richer-evidence confirmation, correction conflict, memory disabled, unsaved habit draft recovery, pause/drop feedback, failed reminder request, rehearsal stop/cancel and hidden personal data on learning pages.
- [ ] Run focused Vitest tests and confirm intended failures.
- [x] Implement disclosures and controls using existing form/draft primitives. Distinguish assistant interpretation, observed attempt and user statement in plain language. Preserve current selected conversation and voice ownership; a rehearsal's ongoing turn uses the established composer/stream. No reminders or check-ins inferred merely from viewing a page.
- [ ] Export real-backend fixtures, test fake parity, typecheck, and browser-check 360/768/1440 widths, keyboard focus return, themes and reload during pending reply.
- [ ] Commit UI and contract evidence.

### Task 5: C5. Personal companion acceptance and whole-app regression review

**Files:** Create `tests/test_personal_coaching_flow.py`, `docs/release/2026-10-29-companion-personal-evidence.md`; extend frozen companion observations and existing feel cases.

- [ ] Test remember → explain → edit → next packed turn; habit propose → accept → blocked → shrink proposal → pause; rehearsal → stop → reflection. Include deleted transcript/source, queued stale job, repeated requests and learning-context privacy assertions.
- [ ] Run focused tests, then the backend/UI/build checks in A7, lifecycle classification and backup drill after final schema changes. Review every new capability's enablement separately.
- [ ] Run synthetic demo scenarios and record human-only questions as pending. A live sample requires an explicitly approved numeric provider cap; use the existing aggregate runner/budget path. Track whether coaching felt helpful or burdensome without inferring clinical outcomes from engagement.
- [ ] Independent code/content review, reconcile findings, and owner acceptance before default enablement. Verify settings, pauses, quiet hours, correction and deletion in the real browser.
- [ ] Commit actual evidence and update README/roadmap to reflect delivered behavior and open quality checks.

## Handoff and limits

This extends general coaching already approved by the owner. Medical/clinical scope, individualized fitness programs, automatic access to personal applications, sending messages to other people, original-app edits, continuous surveillance, and live provider spending remain outside these plans. Later freehand/voice expansions depend on measured usefulness and costs rather than being implicit completion requirements.
