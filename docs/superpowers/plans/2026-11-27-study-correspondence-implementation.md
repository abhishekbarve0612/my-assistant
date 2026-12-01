# Personalized Study Correspondence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the unreviewed Study Coach prototype with target-bound, adaptive study correspondence that safely accepts verified replies and pauses when replanning is needed.

**Architecture:** The canonical daily planner, actions, evidence, source revisions, and budget admission remain the source of truth. Study-specific resource selection, correspondence, and engagement state adapt those services through narrow interfaces; they do not create a second planner or evidence ledger. An independent review first settles protected storage and inbound-Gmail boundaries.

**Tech Stack:** Python 3.12, FastAPI, SQLite, existing job worker, Google Gmail OAuth, React/TypeScript, pytest, Vitest.

**Spec:** `docs/superpowers/specs/2026-11-26-study-coach-design.md`

## Global Constraints

- Implement the approved product behavior on `main`. Keep protected study content in the
  encrypted vault while the shared storage decision remains open.
- Keep `DailyPlanner`, actions, learning evidence, source revisions, and budget admission canonical.
- Never store course credentials, session cookies, payment data, or a general mailbox archive.
- Read inbound email only from the verified owner address in an assistant-generated matching study thread.
- One morning and one evening message are the normal daily maximum; silence is unknown, not failure.
- The selected target cannot expand without an explicit owner decision. Setup aligns on
  direction and constraints, not a detailed calendar or individual-task approval; no
  streaks, guilt, debt, diagnosis, or productivity-gated rest.
- Run no live Gmail or paid-model tests without explicit owner approval and a budget cap.

## Review Focus

- A Gmail message with a matching-looking subject but no valid thread/header key is ignored; Task 5 pins this down.
- A reply that mixes "too much" with a clear new deadline updates the deadline and adjusts workload; ambiguity prompts a focused question; Task 5 pins this down.
- Repeated no-response days stop daily mail without recording missed work as failure; Task 6 pins this down.
- A prerequisite suggestion remains inside the selected target and explains why it displaced the course order; Task 3 pins this down.
- Protected correspondence never leaks into logs, job payloads, backups, or an unencrypted search index; Task 2 pins this down.

---

### Task 1: Independent architecture review and decision record

**Files:**
- Modify: `docs/review/2026-11-27-study-coach-correspondence-review-brief.md`
- Modify: `docs/superpowers/specs/2026-11-26-study-coach-design.md`
- Modify: `docs/superpowers/plans/2026-11-27-study-correspondence-implementation.md`

**Interfaces:**
- Consumes: the independent review's findings and the prototype boundaries in `src/assistant/study_coach/`.
- Produces: an accepted decision record for protected storage, Gmail scopes/thread matching, reply retention, and sleep/wake catch-up.

- [ ] **Step 1: Obtain a read-only independent review using the review brief**

Expected: a verdict and concrete corrections for the six stated review questions; no product code changes.

- [ ] **Step 2: Record the accepted decisions in the specification**

Add exact decisions for the encryption/key-recovery boundary, message-ID/thread-key validation, quoted-text retention, and the one-current-message wake rule.

- [ ] **Step 3: Reconcile this plan with accepted review corrections**

Replace any conditional storage or OAuth detail below with the accepted concrete interface before starting Task 2.

- [ ] **Step 4: Commit**

```bash
git add docs/review docs/superpowers/specs docs/superpowers/plans
git commit -m "docs: accept study correspondence architecture review"
```

### Task 2: Replace the prototype persistence boundary

**Files:**
- Modify: `src/assistant/study_coach/schema.py`
- Modify: `src/assistant/core/migrations.py`
- Modify: `src/assistant/study_coach/service.py`
- Modify: `src/assistant/study_coach/vault.py`
- Test: `tests/test_study_coach_vault.py`
- Test: `tests/test_study_coach_service.py`

**Interfaces:**
- Consumes: Task 1's accepted protection decision and existing owner/workspace scoping.
- Produces: `StudyDirection`, `StudyResource`, `StudyCorrespondence`, and `StudyEngagementState` records with idempotent owner-scoped operations.

- [ ] **Step 1: Write failing protection and canonical-data tests**

```python
def test_study_correspondence_is_protected_without_copying_a_plaintext_source_or_action(): ...
def test_deleting_a_track_removes_its_protected_correspondence_and_derived_records(): ...
```

- [ ] **Step 2: Run the focused tests to verify failure**

Run: `uv run pytest tests/test_study_coach_vault.py tests/test_study_coach_service.py -q`

Expected: FAIL because the prototype vault duplicates planning state rather than using the accepted boundary.

- [ ] **Step 3: Implement the accepted record boundary**

Keep source revisions, actions, daily plans, and learning evidence canonical. Persist only study-specific configuration, protected correspondence, and engagement transitions in the accepted storage boundary; expose typed owner-scoped service methods.

- [ ] **Step 4: Run the focused tests to verify success**

Run: `uv run pytest tests/test_study_coach_vault.py tests/test_study_coach_service.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/assistant/study_coach src/assistant/core/migrations.py tests/test_study_coach_vault.py tests/test_study_coach_service.py
git commit -m "feat: align study coach records with canonical services"
```

### Task 3: Build target-bound resources and study context

**Files:**
- Modify: `src/assistant/study_coach/service.py`
- Modify: `src/assistant/study_coach/jobs.py`
- Modify: `src/assistant/agent/prompts/study_milestone_extract.md`
- Modify: `src/assistant/agent/policies.py`
- Test: `tests/test_study_coach_service.py`
- Test: `tests/test_study_coach_routes.py`

**Interfaces:**
- Consumes: Task 2 records, captured source revisions, `DailyPlanner`, and evidence/task summaries.
- Produces: `build_context(ctx, direction_id) -> StudyContext` and source-backed `CurriculumCandidate` working material.

- [ ] **Step 1: Write failing target-bound context tests**

```python
def test_system_design_track_can_suggest_not_add_spring_boot_history(): ...
def test_candidate_can_reorder_course_for_explained_prerequisite(): ...
```

- [ ] **Step 2: Run the focused tests to verify failure**

Run: `uv run pytest tests/test_study_coach_service.py tests/test_study_coach_routes.py -q`

Expected: FAIL because the extraction prompt preserves provider order and the prototype context is isolated.

- [ ] **Step 3: Implement `build_context` and resource candidates**

Summarize only selected target/resources plus evidence-backed study signals. Update extraction to return source references, likely dependencies, and a rationale; treat provider order as one input. During conversational setup, let the coach recommend a narrower focus, slower start, or deliberate variation. A non-selected topic remains an explicit suggestion, never a candidate added to the direction.

- [ ] **Step 4: Run the focused tests to verify success**

Run: `uv run pytest tests/test_study_coach_service.py tests/test_study_coach_routes.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/assistant/study_coach src/assistant/agent/prompts/study_milestone_extract.md src/assistant/agent/policies.py tests/test_study_coach_service.py tests/test_study_coach_routes.py
git commit -m "feat: add target-bound study context"
```

### Task 4: Integrate adaptive choices with the canonical planner

**Files:**
- Modify: `src/assistant/coaching/daily.py`
- Modify: `src/assistant/debrief/service.py`
- Modify: `src/assistant/study_coach/service.py`
- Test: `tests/test_daily_plans.py`
- Test: `tests/test_study_coach_service.py`

**Interfaces:**
- Consumes: Task 3's candidates/context and `DailyPlanner.save(...)`.
- Produces: `recommend_next_step(ctx, direction_id, local_date) -> StudyRecommendation`; represent selected work as canonical suggested actions, without requiring acceptance.

- [ ] **Step 1: Write failing planning tests**

```python
def test_recommendation_fits_intensive_pace_without_exceeding_available_minutes(): ...
def test_too_much_reply_shrinks_tomorrow_without_marking_mastery(): ...
def test_repeated_success_adjusts_workload_within_chosen_intensity(): ...
```

- [ ] **Step 2: Run the focused tests to verify failure**

Run: `uv run pytest tests/test_daily_plans.py tests/test_study_coach_service.py -q`

Expected: FAIL because the prototype independently selects milestones and does not write canonical plan/evidence state.

- [ ] **Step 3: Implement recommendation-to-plan adaptation**

Use the current plan revision and accepted-action protections. Preserve the selected suggestion across rebuilds until superseded, and bind correspondence to the exact selection sent. Return a primary step, why-now explanation, effort, finish condition, direct resource link, and smaller alternative without waiting for owner acceptance. Persist self-report separately from evidence; apply clear explicit setting changes and clarify ambiguity. Keep a deadline-aware pacing model private by default; show a short horizon only when asked.

- [ ] **Step 4: Run the focused tests to verify success**

Run: `uv run pytest tests/test_daily_plans.py tests/test_study_coach_service.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/assistant/coaching/daily.py src/assistant/debrief/service.py src/assistant/study_coach/service.py tests/test_daily_plans.py tests/test_study_coach_service.py
git commit -m "feat: adapt canonical plans from study correspondence"
```

### Task 5: Add verified inbound/outbound study correspondence

**Files:**
- Modify: `src/assistant/study_coach/email.py`
- Modify: `src/assistant/study_coach/delivery.py`
- Modify: `src/assistant/mail/gmail.py`
- Modify: `src/assistant/mail/jobs.py`
- Modify: `src/assistant/features.py`
- Test: `tests/test_mail.py`
- Test: `tests/test_study_coach_service.py`

**Interfaces:**
- Consumes: Task 2 correspondence storage and Task 4 recommendations.
- Produces: `receive_study_reply(ctx, message: MatchedStudyMessage) -> StudyReplyResult` and idempotent outbox delivery states.

- [ ] **Step 1: Write failing inbound-message tests**

```python
def test_only_verified_owner_reply_with_matching_message_headers_is_read(): ...
def test_ambiguous_deadline_change_creates_a_confirmation_not_a_mutation(): ...
def test_unknown_gmail_send_is_not_retried_automatically(): ...
```

- [ ] **Step 2: Run the focused tests to verify failure**

Run: `uv run pytest tests/test_mail.py tests/test_study_coach_service.py -q`

Expected: FAIL because the mail service only scans label-selected suggestions and the prototype only sends mail.

- [ ] **Step 3: Implement thread-matched correspondence**

Use Task 1's accepted OAuth and header contract. Verify sender and thread key before reading a body, strip quoted content, record protected correspondence, and map the reply to a constrained self-report, explicit pause/resume, or confirmation question. Permit one bounded acknowledgement; recipient, state transition, and retries remain deterministic.

- [ ] **Step 4: Run the focused tests to verify success**

Run: `uv run pytest tests/test_mail.py tests/test_study_coach_service.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/assistant/study_coach/email.py src/assistant/study_coach/delivery.py src/assistant/mail/gmail.py src/assistant/mail/jobs.py src/assistant/features.py tests/test_mail.py tests/test_study_coach_service.py
git commit -m "feat: process verified study correspondence"
```

### Task 6: Add the replan circuit breaker and calm UI

**Files:**
- Modify: `src/assistant/study_coach/service.py`
- Modify: `src/assistant/study_coach/delivery.py`
- Modify: `src/assistant/study_coach/routes.py`
- Modify: `web/src/features/study-coach/StudyCoachView.tsx`
- Modify: `web/src/api/contracts.ts`
- Test: `tests/test_study_coach_service.py`
- Test: `tests/test_study_coach_routes.py`
- Test: `web/src/features/study-coach/StudyCoachView.test.tsx`

**Interfaces:**
- Consumes: Task 5 reply results and delivery records.
- Produces: `evaluate_engagement(ctx, local_date) -> StudyEngagementState` and pause/resume/replan endpoints.

- [ ] **Step 1: Write failing state-transition and UI tests**

```python
def test_repeated_failed_adjustments_send_one_reset_then_stop_daily_mail(): ...
def test_low_touch_pause_sends_no_more_than_four_weekly_notes_then_pauses(): ...
```

```tsx
it("shows a task-free replan invitation and preserves the prior track", async () => { ... });
```

- [ ] **Step 2: Run the focused tests to verify failure**

Run: `uv run pytest tests/test_study_coach_service.py tests/test_study_coach_routes.py -q && npm --prefix web test -- --run StudyCoachView.test.tsx`

Expected: FAIL because delivery remains daily and the UI exposes no engagement state.

- [ ] **Step 3: Implement engagement transitions and controls**

Apply the specification's separate inactivity and reported-overload triggers; silence is not a failure. Send one task-free reset invitation, then at most four weekly no-pressure notes, then pause. Preserve history on resume and provide free-form replanning, pace, direct pause, and delivery-status controls without a source-audit screen.

- [ ] **Step 4: Run the focused tests to verify success**

Run: `uv run pytest tests/test_study_coach_service.py tests/test_study_coach_routes.py -q && npm --prefix web test -- --run StudyCoachView.test.tsx`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/assistant/study_coach web/src/features/study-coach web/src/api/contracts.ts tests/test_study_coach_service.py tests/test_study_coach_routes.py
git commit -m "feat: pause and replan study correspondence"
```

### Task 7: Evaluate, operate, and release safely

**Files:**
- Modify: `docs/operations/setup.md`
- Modify: `docs/operations/backup-restore.md`
- Create: `evals/study_correspondence/README.md`
- Create: `evals/study_correspondence/cases.toml`
- Create: `docs/release/2026-11-27-study-correspondence.md`

**Interfaces:**
- Consumes: Tasks 2–6.
- Produces: reproducible deterministic evaluation, live-review protocol, and recovery/delivery operational evidence.

- [ ] **Step 1: Add deterministic evaluation cases**

Cover source reordering, unselected-topic suggestions, too-much replies, ambiguous changes, thread forgery, quote stripping, unknown sends, silence, reset, weekly cap, resume, and protected backup/restore.

- [ ] **Step 2: Run deterministic, backend, frontend, and backup checks**

Run: `uv run pytest tests/test_study_coach_service.py tests/test_study_coach_routes.py tests/test_mail.py -q && npm --prefix web run typecheck && npm --prefix web test -- --run && uv run python scripts/backup-drill.py`

Expected: PASS; report live-quality work separately and only after owner-approved cost cap.

- [ ] **Step 3: Document consent, recovery, and local-sleep limits**

State exactly which Gmail scope is requested, what replies are read, how to revoke it, how unknown sends appear, and that a sleeping Mac cannot promise exact-time delivery.

- [ ] **Step 4: Commit**

```bash
git add docs/operations docs/release evals/study_correspondence
git commit -m "docs: add study correspondence release evidence"
```

## Self-Review

- **Spec coverage:** Tasks 2–4 cover target boundary, flexible curriculum, canonical plans, and context signals; Task 5 covers reply safety and delivery; Task 6 covers replan/pause; Task 7 covers operations. Task 1 deliberately blocks code until independent review resolves the remaining storage and Gmail decisions.
- **Step scan:** The test bodies are placeholders and several interfaces remain unresolved; this is not yet an executable implementation plan. Task 1 must replace them with concrete contracts and behavioral assertions.
- **Type consistency:** `StudyContext`, `StudyRecommendation`, `MatchedStudyMessage`, `StudyReplyResult`, and `StudyEngagementState` are introduced by the task that first produces them and consumed only later.
- **Review focus:** Each listed risk is assigned to Tasks 2, 3, 5, or 6 with a named test.
- **Proportion:** The plan names interfaces and checks without duplicating implementation bodies; Task 1 prevents the unresolved architecture from being guessed into code.

## Execution Handoff

The independent review is recorded in
[the architecture review](../../review/2026-11-27-study-correspondence-independent-review.md).
The owner then authorized implementation on `main`. The implementation consults the
canonical planner for remaining time and reads attempt counts from an explicitly linked
learning workspace. Study-specific suggestions and correspondence stay encrypted in the
existing vault. Moving recommendation content into canonical planner storage still depends
on the shared encryption and recovery design.
