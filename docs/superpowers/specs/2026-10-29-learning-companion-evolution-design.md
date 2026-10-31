# Learning companion evolution

Date: 29 October 2026. Status: **owner-approved implementation delivered opt-in; live quality and final acceptance gates remain open**. The owner approved this package with "start working on it then". Paid evaluation still requires a separate numeric cap.

## 1. Intent and authorization

The owner asked to proceed with all seven suggestions from the companion discussion and the recommended sequence: strengthen learning, add drawing and missions, and deepen personal coaching. Include the evaluation recommendation too: existing functionality must be assessed rather than assumed effective. The product serves the owner first, including days with limited time, distraction, difficulty starting, or uncertainty about prerequisites.

The seven accepted directions are: (1) useful help when stuck, (2) varied participation, (3) notes connected to personal learning history, (4) missions where understanding affects the outcome, (5) gradually reduced assistance, (6) everyday communication and habit practice, and (7) understandable, correctable memory. Approval covers these directions, not the specific defaults proposed below. This is an additive design over the original formal specification; it does not rewrite historical release claims.

The owner's Codex usage is available for this work. That is not a provider API spending cap. Do not read credentials, change model settings, start live provider calls, contact people, publish, or modify reference application checkouts as part of planning. Implementation follows owner review of this package, as required by AGENTS.md and the review brief.

## 2. Existing foundations and confirmed gaps

Sources checked: README, formal specification, roadmap, recent release evidence, and current source on 29 October. CodeGraph CLI was used because MCP tools were unavailable; its healthy index omits the current maps/notes packages and some labs code, so targeted current source reads cover those gaps. Do not assume index health means exhaustive coverage.

| Direction | Reuse | Addition required |
| --- | --- | --- |
| Stuck help | `maps/learn.py` fixed lesson steps; existing repair proposals and misconception exercises | A bounded, correctable stuck episode, intervention choice, and outcome |
| Participation | `learning/exercises.py`: explain/apply/spot_mistake/compare/teach_back; `labs/service.py`: predictions | Structured answers, validated activities, topic targets, shared attempt evidence |
| Personal notes | `notes/spec.py`, `engine.py`, `render.py`, `sketch.py`; immutable library revisions | Separate personal teaching overlays; skim view; revision-safe anchors |
| Missions | Deterministic labs and progressive workshops | Checked mission catalog, branching runs, checkpoints, debriefs |
| Reduced assistance | Exercise hint tracking and misconception resolution; Learn checks | Durable assistance events, actual submitted answers, conservative evidence summaries |
| Personal growth | Mentor practices, routine, reflections, quiet hours, opt-in goals | Cue-based habit experiments and bounded conversation rehearsals |
| Memory | Memory proposals, correction/forgetting, provenance, personal-context controls | Explicit basis and freshness, evidence explanations, next-turn correction checks |

Important current limitation: Learn check records hold question/outcome/time, not the submitted answer, hint history, or an attempt link. Existing `right` checks cannot establish independent performance. Existing map evidence also mixes some hinted/partial successes into strengths. Fix evidence semantics before building progression on top of them. The historical statements that V1–V4 are built remain separate from live teaching quality; recent evidence describes predominantly demo-model checks.

## 3. Goals, constraints, and approaches

Success means a conversation leads to a manageable attempt, useful feedback, a durable stopping point, and a more appropriate next encounter. Evidence of success is useful work and retained independent ability, not generated pages, chat length, or streak maintenance.

Keep Python 3.12+, FastAPI, SQLite, the existing worker and ModelPort, React 18 and TypeScript, shared themes and controls. No new runtime service, vector database, generic agent framework, generated executable JavaScript, always-on screen capture, or continuous vision/voice pipeline is needed. Preserve user-written notes, stable IDs, exports, backup/restore, owner/workspace boundaries, hint policies, and the existing Answer mode.

Approaches considered:

1. Prompt-only expansion: cheapest initially, but cannot reliably preserve attempts, distinguish assistance, resume activities, or anchor note overlays.
2. **Extend the existing services with small structured records and deterministic renderers.** Recommended approach carried forward from the owner's acceptance of the suggestions. It reuses existing learning/notes/labs/memory infrastructure and permits inexpensive local interaction.
3. A separate tutor platform with continuous multimodal agents: greater freedom, but duplicates records, adds operating cost and latency, and expands scope before learning quality is demonstrated. Defer.

The detailed engineering choices and numerical limits below are the author's proposals, not preferences attributed to the owner. The builder may choose internal names/layout algorithms within these public contracts, but must not silently weaken evidence, privacy, cost, or resumption behavior.

## 4. Shared learning and assistance contracts

### 4.1 Records

Add `learning_activity_runs` for activity instances, `learning_activity_events` for ordered assistance/submission events, and `attempt_contexts` for additive metadata on existing attempts. All contain `owner_id`, applicable `workspace_id`, timestamps, provenance, and foreign keys. Every new table must be classified in `lifecycle/tables.py`; workspace deletion, source invalidation, export and restore are part of each task, not a later cleanup.

`AttemptContext` fields: `attempt_id`, optional `topic_id`, optional `activity_run_id`, `assistance` (`unknown|worked_example|guided|independent`), `assessment` (`self_report|model_rubric|deterministic`), `task_family`, `variant_id`, `submitted_at`, and `source_refs`. Existing `EvidenceType` is unchanged: this is additional context, not a replacement or client-selectable proof type. Preserve hint counts and solution exposure even if later work is correct.

`LearningEvidence.record_submission(ctx, workspace_id, attempt: AttemptInput, context: SubmissionContext, request_id: str) -> AttemptResult` creates one attempt plus its context atomically. `SubmissionContext` is a frozen internal dataclass; public request bodies cannot supply assessment, assistance, or authority-bearing event counts. Existing `LearningService.record` remains compatible. Use the existing attempt/feedback/dispute system rather than parallel score records. A single database transaction owns the attempt, context, relevant event, and operation receipt; avoid nested service writes.

`LearningEvidence.summary(ctx, topic_id: str) -> dict` returns separate `with_help`, `independent_in_session`, `different_task`, `delayed`, `unknown`, and `disputed` counts plus supporting attempt IDs. Independent means no recorded hint/example/solution exposure in that activity or a prior run of the same canonical task variant before submission; it does not prove absence of outside help. Exposure is keyed by owner, reviewed task family/version and variant identity, across exercise/board/mission restarts and dates. Store an answer-content fingerprint too: duplicating an unchanged reviewed variant under a new run ID cannot reset exposure. An exposed variant may provide useful rehearsal/delayed recall, but does not become a novel independent/transfer demonstration. Unreviewed/generated variants without reliable lineage remain unknown for novelty. Legacy checks stay visible as `unknown` and are never backfilled as independent.

Novel variants are meaningful only within reviewed task families with distinct checked variant IDs; model-invented IDs alone do not prove transfer. Delayed evidence requires a separate submitted attempt at least 24 hours later. Self-reported grades and disputed reviews cannot promote an independent evidence claim. Do not invent a universal mastery percentage. Preserve existing owner-selected topic status separately from the computed evidence label.

### 4.2 Assistance and lesson integration

Server-side reveal/hint actions append ordered, idempotent events before returning content. Activity public views exclude private answer keys, rubrics that disclose the answer, future mission outcomes, and unopened teaching steps. Events use expected revision and request ID; stale writes return conflict with current state. Retry must return the same result, not another attempt or charge.

New Learn checks link to an actual activity submission/attempt bound to the current owner, workspace, thread, Learn session and checkpoint ID. Allocate a new checkpoint ID whenever re-explanation returns to check. A persisted assessment supplies the outcome; the model cannot manufacture evidence by calling `learn_step` with `right`. A unique assessment attachment prevents one attempt finishing multiple checkpoints; idempotent replay may return the same checkpoint result. Reject old/wrong-session submissions and callbacks after the checkpoint changed. Retain compatibility for old callers, but unlinked checks remain unverified and do not increase independent evidence. Do not infer hints by trusting a model count or the browser alone. A model that leaks an answer in ordinary prose creates an unresolved exposure risk; use conservative assistance classification when exposure cannot be established, and evaluate that failure explicitly.

Assistance progression is a suggestion, never a lock: worked example → guided completion → independent variant → later revisit. No forced quiz after every ordinary answer. Interview behavior remains separate; entering tutoring is explicit and recorded.

`AssistancePlanner.suggest(ctx, topic_id: str) -> dict` is a no-call selector returning `level`, `reason`, supporting attempt IDs and an optional reviewed next variant. A correct non-disputed guided assessment offers a fresh reviewed independent variant; a wrong/partial attempt offers guidance, and two unsuccessful interventions offer a prerequisite/smaller step/pause. Independent success offers a later revisit using the existing review schedule, not an immediate forced quiz. Unknown evidence offers a choice without an ability claim. The owner can override every suggestion. Where no reviewed variant exists, offer to request an activity without promising it is a validated transfer check.

## 5. Stuck episodes and activity palette (release A)

`StuckInput` has `thread_id`, optional `topic_id`, `message` (1–2,000 characters), and optional owner-chosen `reason` (`unclear_term|missing_prerequisite|cannot_apply|too_large|hard_to_start|unknown`). The system may propose a reason but cannot store it as a personality trait or confirmed memory.

`StuckService.start(ctx, input: StuckInput, request_id: str) -> dict`; `choose(ctx, episode_id: str, intervention: str, expected_revision: int, request_id: str) -> dict`; `finish(ctx, episode_id: str, outcome: str, expected_revision: int, request_id: str) -> dict`. Interventions: `clarify`, `prerequisite_check`, `new_example`, `diagram`, `smaller_step`, `pause`. Episode outcomes: `helped|not_yet|paused|dismissed`. Offer one question or one tiny activity; do not make the owner complete an intake interview. Limit an episode to two unsuccessful intervention attempts, then offer a prerequisite, smaller goal, pause, or continuation by choice. Preserve the original lesson step and return point.

`ActivityService.create(ctx, workspace_id: str, spec: ActivitySpec, request_id: str) -> dict`; `get(ctx, run_id: str) -> dict`; `act(ctx, run_id: str, action: ActivityAction, expected_revision: int, request_id: str) -> dict`. `ActivitySpec` is a versioned Pydantic discriminated union; private evaluators and public views are separate models. All reference IDs must resolve within scope. Generated activities use the existing queued policy and usage accounting, with one repair attempt; malformed output stays unavailable rather than becoming fabricated practice.

Initial structured types: `choose` (single choice including MCQ), `order`, `predict`, `spot_mistake`, `explain`, `compare`, `complete_diagram`, `teach_back`. Existing formats map to these rather than being replaced. Use authored, tested answer keys for deterministic ordering/selection/numeric predictions; free-form explanations and semantic diagram answers use a visible model rubric, or an honest self-review fallback when no model is configured. A checked schema is not a checked factual answer key.

Limits: 2–6 choices, at most 8 ordered items, 12 diagram nodes, 16 diagram edges, 4,000 answer characters, 3 offered hints; answer/reveal remains possible after the cap. No new activities generated on render or reload. Start with six reviewed fixtures spanning software, a general conceptual subject, and ordinary work communication; topic-based generation must also work without a pre-existing misconception. Difficulty/format choices follow recent attempts, user preference, and constraints; do not assign fixed learning-style labels.

UI: a small "I'm stuck" action and optional activity area inside the current conversation. Preserve the composer, drafts, focus mode, ordinary chat, streaming and stop. Every drag operation has buttons or keyboard equivalents. Resume reloads saved state. Conflicting/stale responses never replace a newly selected thread's work.

## 6. Personal teaching overlays and skim reading (release A)

Keep the assistant-authored teacher marks already in notes. Add personalized overlays in `note_learning_overlays`; do not rewrite the underlying note. `NoteOverlayInput` has `note_id`, `revision_id`, `anchor_key`, `kind` (`trap|helpful_example|question|connection|return_here`), `text` (1–600 characters), and supporting learning refs. `OverlayService.propose(ctx, input, request_id)`, `list(ctx, note_id, revision_id)`, and `decide(ctx, overlay_id, decision: accept|dismiss, expected_revision, request_id)` return JSON dictionaries.

Generated new notes get stable, deterministic section/block anchor keys derived from their structured representation. Store a complete revision-level anchor/build manifest, not just the latest addition's spec: current note updates append HTML while storing the new segment's spec. Namespace anchors by immutable segment ID and retain earlier segments in the manifest. If earlier structured content is unavailable or owner edits invalidate it, mark the manifest incomplete and use checked section/whole-revision fallback; never call an addition's summary the complete note summary. Existing/custom HTML gets section-level anchors from existing extracted structure; if absent/ambiguous, attach to the whole revision. The scriptless sandbox stays unchanged: overlays and questions live in an adjacent native panel. Never inspect the frame DOM, inject script, or use imprecise character offsets across revisions. A new note revision does not automatically inherit old overlays; show them under their exact earlier revision until explicitly re-proposed for the new one with checked anchors.

Personal overlays use learning records only. Personal Me reflections must not enter library generation or exports of standalone study notes through an overlay. Removing a supporting attempt/source invalidates its derived overlay; show an unavailable marker without retaining forgotten text. Manual owner-edited note text remains owner-controlled.

Skim mode shows an existing generated summary, one selected diagram when available, one trap, and one hidden-answer question. It is a native companion panel, leaving the stored page intact. It requires no model call to toggle. Missing structured content falls back to available headings/excerpts and explicitly states when no checked question exists. Keep colors paired with labels/icons, reading order, and theme contrast.

## 7. Drawing and missions (release B)

### 7.1 Structured teaching board

`SceneSpec` version 1 describes a 1,000×700 logical canvas, up to 12 labeled nodes, 16 edges, and 12 ordered reveal steps. Each step contains a short caption and explicit visible element IDs. Labels are plain text (max 120 characters), coordinates finite and bounded, IDs unique, edge endpoints valid. No HTML, arbitrary SVG, scripts, remote assets, event-handler strings, or model-generated code.

`BoardService.create(ctx, workspace_id, thread_id, scene: SceneSpec, request_id) -> dict`; `act(ctx, board_id, action: BoardAction, expected_revision, request_id) -> dict`; `get(ctx, board_id) -> dict`. Actions: `next|previous|restart|label|connect|clear_marks`. Stored tables: `teaching_boards`, `teaching_board_events`. Preserve immutable teacher scene and separate owner marks; use local React/SVG rendering with an equivalent ordered text description. Reuse note diagram concepts without exposing notes' SVG generator as arbitrary application markup.

Stepping, label placement, linking, and replay need no model calls. Save actions with expected revision; reload resumes the board. Ask for explanation/evaluation only when requested or at the next intended lesson checkpoint. Initial board interaction is labels/connections, not unrestricted handwriting or vision grading; optional future freehand input and snapshot review need a separate budget and accessibility decision. This is the inexpensive useful first version, with explicit scope.

### 7.2 Reviewed missions

Use three authored mission families first: debug a failing service, choose a design under changing constraints, and challenge a flawed assistant explanation. `MissionSpec` has immutable `catalog_id`, `version`, topic tags, at most 5 checkpoints, public situation/choices, private transition rules/feedback, and rubric references. Schema and factual checks are different gates. The deliberately flawed answer is labeled as an exercise from the beginning. No arbitrary generated mission logic or code execution.

`MissionService.start(ctx, workspace_id, catalog_id, request_id) -> dict`; `act(ctx, run_id, action: MissionAction, expected_revision, request_id) -> dict`; `get(ctx, run_id) -> dict`. Tables: `learning_mission_runs`, `learning_mission_events`. Each assessed checkpoint delegates to ActivityService and shared attempt evidence; no parallel mastery ledger. Public responses omit future branches, answers and private evaluator data. Consequences are deterministic fictional teaching outcomes; scores never imply real-world system performance.

Debrief names a decision, its consequence, one supported gap, and an optional next attempt. No leaderboard, guilt, broken-streak penalty, or reward for merely revealing content. Existing labs remain available for deterministic numeric simulations. The owner can stop, resume, or switch to explanation without losing work.

## 8. Inspectable memory and personal coaching (release C)

### 8.1 Memory basis and correction

Extend existing memory records/proposals additively with `basis` (`owner_statement|observed_attempts|assistant_hypothesis|legacy_unknown`), optional `review_after`, and `last_confirmed_at`. Preserve existing kind, scope, refs, personal flag, and correction/forget cascade. All legacy records become `legacy_unknown`; do not guess origin. Assistant hypotheses require confirmation. An observation must link to actual available attempts and cannot become a general personality diagnosis.

`MemoryService.explain(ctx, record_id: str) -> dict` returns basis, allowed supporting refs, freshness, and existing correction/forget affordances. Keep existing remember/propose APIs compatible through optional keyword-only metadata and validation. Correction must invalidate derived context and cached summaries before the next turn; forgetting must remove active derived text, not just hide the record in the list. Expired hypotheses are excluded until reviewed; owner-confirmed facts are marked for review rather than silently treated as false.

Proposal duplicate identity is `(owner_id, workspace-or-global, personal, kind, normalized_text)`, never text alone across scopes. Exact metadata repeats are idempotent; changed basis, evidence or freshness creates a reviewable update tied to the existing record/revision. Acceptance atomically preserves checked refs, source thread/message, scope, basis and confirmation timestamps. Owner-edited proposal wording becomes an owner statement and cannot retain an unrelated observed-attempt claim. The backend validates basis authority; a model cannot self-certify an owner statement or verified observation. A stale update must conflict, not overwrite a corrected record.

Do not store or expose personal data to learning roles through these new fields. "Independent in this session" is a statement about recorded activity, not a claim that the assistant knows everything the owner did.

### 8.2 Habit experiments

`HabitInput` has an existing personal `goal_id`, title, cue, action, obstacle, smaller_action, optional owner-local `review_on`, and `support_mode` (`listen|perspective|plan`). Limits: title 120, each remaining text field 600 characters. `HabitService.propose(ctx, input, request_id)`, `decide(ctx, id, decision: accept|dismiss, expected_revision, request_id)`, `check_in(ctx, id, report: HabitReport, expected_revision, request_id)`, and `transition(ctx, id, state: paused|active|dropped|completed, expected_revision, request_id)` return dicts.

Store `habit_experiments` and `habit_checkins`. Only accepted experiments are active. `HabitReport.outcome` is `done|smaller|skipped|blocked` with an optional obstacle note. Check-ins are self-report, not clinical or fitness measurement. A missed day creates no debt; a review offers keep/change/shrink/pause/drop. Changes to an accepted experiment are proposals. No notification is created implicitly; owner-requested reminders use the existing scheduler, quiet hours, cap and snooze. Mentor context includes these records only in personal scope. Pain/illness/stop continue to invoke current care rules. No diagnosis, diet, treatment, or individualized training prescription.

### 8.3 Communication rehearsal

`RehearsalInput` has situation, desired behavior, counterpart role, intensity (`gentle|ordinary|challenging`) and support mode (`listen|perspective|plan`, default `perspective`); text fields max 1,000. `RehearsalService.start(ctx, input, request_id)`, `reply(ctx, id, message: str, expected_revision, request_id)`, `finish(ctx, id, expected_revision, request_id)`, and `transition(ctx, id, state: active|paused|ended, expected_revision, request_id)` return dicts. Store `communication_rehearsals` and `communication_rehearsal_turns` in the personal workspace. Use the existing conversation/model pathway, budgets, and stop handling; at most six counterpart turns, then offer a debrief or owner-selected continuation through a new segment. Finishing without provider feedback is allowed and returns an explicit unavailable debrief rather than trapping the owner in an active session.

Debrief quotes the owner's words, describes one behavior that worked and one possible alternative, and offers a real-world experiment. These are coaching observations, not personality scores or predictions of another person's reaction. Listening mode avoids an unsolicited action list. End/skip is always available, including during a provider failure. Demo mode offers an authored roleplay or clearly says feedback is unavailable. Nothing is sent to the real counterpart.

Rehearsal threads have a server-enforced simulation binding. During counterpart turns, no real reminder, suggestion acceptance, memory/profile proposal, reflection save, or other state-changing personal tool may execute, even if a model emits a forced tool call. Only rehearsal-internal progression and care/stop are allowed. Scenario/transcript/summary data stays labeled simulation and excluded from ordinary memory extraction and conversation retrieval; it can be retrieved only explicitly as a rehearsal. Saving a real reflection, memory or habit afterward requires a separate explicit owner action outside the simulation, with checked provenance.

All ordinary chat entry points into a bound thread enforce rehearsal role, state, segment cap and transcript linkage. Use the existing before-turn hook for preflight plus an atomic guard inside turn creation to close stop/finish races; use completion handling to link completed/stopped/failed turns consistently. Role overrides cannot turn the thread into an unrestricted mentor. Resume/continuation is explicit; replay of an accepted request remains available after finishing but cannot generate a new turn. Terminal threads may be viewed/exported, not continued as ordinary chat.

## 9. Integration, cost, and usability

Public APIs live under existing authenticated `/api` registration: `/learning/activities`, `/learning/stuck`, `/notes/{id}/learning-overlays`, `/learning/boards`, `/learning/missions`, `/me/habits`, `/me/rehearsals`, plus memory explanation. Each resource read checks owner and workspace; each mutation takes request ID and expected revision where applicable. Resource creation is idempotent too. Request models forbid unknown fields. Response types are maintained in feature API files and recorded real-backend fixtures; fake API support must not replace real route tests.

Reuse `practice` tool actions for activities/stuck/boards/missions and existing mentor tooling for coaching. Keep correction, forgetting, destructive operations, and accepted-goal changes as explicit owner actions. Role checks apply to grouped dispatch as well as advertised tool lists. Tool descriptions cannot grant data access. Draft habit changes stay proposals; "finish rehearsal" does not mark a personal goal complete.

Keep Today, Talk, Learn, Library, and Me entry points; no new top-level destination is required. An interaction panel may collapse without discarding the composer or activity. At 360/768/1440 pixels: keyboard operation, 44-pixel controls, reduced-motion support, readable labels, no page-wide overflow, and an equivalent text path for diagrams. Preserve existing eight theme presets and light/dark behavior. Require applicable UI skills at implementation and maintain DESIGN.md with the chosen integration; this design does not approve a visual redesign.

No provider calls on reads, rendering, refresh, scene stepping, or deterministic mission choices. New generation and grading use the existing reserve/reconcile path, input revision checks, cancellation, and job receipts. Unknown prices or usage are not zero. Show estimate vs recorded cost separately. Live evaluation is opt-in with a numeric USD cap; Codex usage does not supply it. Capture calls, tokens, time to first useful output, completion latency and cost per completed activity/mission/session. Establish performance thresholds from a measured live baseline rather than claiming affordability from token counts alone.

## 10. Delivery and acceptance

Owner-approved implementation plans (implementation authorized in this conversation; current evidence and remaining gates are recorded in each plan):

- [A: adaptive learning and personal notes](../plans/2026-10-29-adaptive-learning-and-notes.md).
- [B: drawing and missions](../plans/2026-10-29-visual-tutoring-and-missions.md).
- [C: memory and personal coaching](../plans/2026-10-29-memory-and-personal-coaching.md).

Order: A baseline → A evidence → A adaptive learning/notes → B → C. Memory correction failures discovered in A are foundational fixes and need not wait for C. Each release is independently useful and has its own evidence report. Do not enable later features simply because their migration landed. Add three backend configuration booleans, default false: `companion_learning_enabled`, `companion_visual_enabled`, `companion_personal_enabled`. Authenticated `GET /learning/companion-capabilities` exposes enabled values for the frontend. Disabled new routes/tools are unavailable; new controls remain hidden. Visual capability requires learning capability. Existing memory correction/privacy fixes apply regardless of flags. Enable each release deliberately after its acceptance checks; these flags do not change spending limits or select providers.

Acceptance scenarios:

1. "I don't understand" produces one bounded intervention; two failures offer a useful alternative without resetting the conversation.
2. A topic with no misconception can produce a checked activity; invalid generated content is rejected with a usable fallback.
3. Hint → correct answer is recorded as assisted. Revealing a solution → replay is not independent. Old right checks stay unknown. A disputed grade is excluded from positive independent evidence.
4. A later reviewed variant can support different-task/delayed evidence, with supporting attempts visible and no universal mastery claim.
5. Personal overlays identify an exact note revision, survive reload, and do not silently move onto changed text. Forgetting supporting material removes derived active text.
6. A board and mission can be completed with a keyboard and resumed after restart. Stepping/replay has zero model calls; private answers are absent from public payloads.
7. A habit can be paused without reminders or accumulated debt. A rehearsal can be stopped without sending anything externally. Personal content never appears in learning context by default.
8. Correcting/forgetting a memory changes the next packed prompt and derived records; disabling memory stops its use and new proposals.
9. Duplicate submissions, stale tabs, budget refusal, cancellation, unavailable models, and deleted sources preserve work and do not double-charge or fabricate success.
10. Export/restore and workspace deletion include every new record; ordinary chat, Learn, DSA, interviews, notes and existing labs retain their contracts.

Quality evaluation uses a frozen set of at least 12 synthetic conversation scenarios: two each for stuck help, independent/assisted practice, note personalization, visual/mission work, memory correction, and coaching. Demo checks validate mechanics; a separate live run with owner-approved numeric cap and human review evaluates teaching. Judge usefulness, correctness, relevance, respect for requested help, burden of starting, and next-day unaided performance where actually observed. A model judge alone does not establish learning benefit. Record skipped/capped cases and uncertainty rather than claiming full acceptance.

## 11. Review decisions to present to the owner

Scope is already accepted. Review these proposed implementation choices: additive shared evidence (no fabricated legacy independence); native note overlays beside the unchanged sandbox; structured label/connection drawing before handwriting/vision; three checked mission families before arbitrary generation; personal coaching retained within Me; staged enablement with separate demo/live claims. No new API spend is requested by this package. Independent review findings and their disposition live in `docs/review/2026-10-29-learning-companion-evolution-review.md`.
