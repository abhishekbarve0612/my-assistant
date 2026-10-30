# Mission implementation checkpoint

Date: 30 October 2026. Scope: reviewed companion plan B3 and the B4 backend API boundary. Implementation is in the isolated `/private/tmp/my-assistant-companion-resume` checkout on `codex/companion-evolution`. The original application checkouts and personal data were not changed.

## Implemented behavior

Three authored version-1 missions have three checkpoints each: `service-investigation`, `design-under-constraints`, and `challenge-the-explanation`. Their initial decision is followed by an assessment and a choice of next step. Every offered decision has a bounded, reasoned fictional consequence. The deliberately flawed assistant answer is labeled from the opening screen.

Each run stores an immutable private catalog snapshot. Public catalog/run views omit future checkpoints, unopened consequences, transition rules, answer keys, and private activity rubrics. Consequences appear only in traversed history. `active`, `paused`, `completed`, and `ended` states are persisted. Request receipts prevent duplicate starts and child activities; revisions reject stale tab actions. Child activity creation and mission progression occur in one database transaction using `ActivityService.create_in_transaction(..., bind_learn=False)`.

Assessment is entirely delegated to ActivityService. A mission callback references the submitted activity; it cannot supply an outcome or assistance claim. A unique mission/checkpoint/activity binding rejects foreign-run activities, unsubmitted activities, wrong checkpoints, and callbacks after progression. Mission activities do not attach to a Learn-session checkpoint. Canonical family/version and variant identities, plus the existing answer fingerprint, preserve hint and solution exposure across new runs and dates. Completing the same known task does not become a novel independent demonstration.

Completion records traversed decisions, linked attempts, selected next step, and a bounded debrief. A `supported_gap` appears only for a saved wrong answer; a correct answer leaves it null. No global mastery, service performance, hiring readiness, or real execution claim is recorded. Reads, choices, replay and progression contain no provider dependency or generation request. Activities in this initial catalog use checked deterministic multiple-choice assessment.

Migration 1260 adds owner-classified `learning_mission_runs`, `learning_mission_events`, and `learning_mission_activities`. Workspace deletion cascades all three. Source invalidation scrubs the snapshot, traversed history, events, bindings, and mission receipt results. Owner exports include mission rows and bindings. Backup/restore retains the exact public run and passes foreign-key checks.

## API and integration contract

All paths below use existing authenticated `/api/v1` registration and the visual capability gate. Disabled capability responses return 404. Request models forbid unknown fields.

- `GET /learning/missions/catalog` returns `{ "items": MissionCatalogItem[] }`.
- `POST /learning/missions` takes `{ "workspace_id", "catalog_id", "thread_id"?: string | null, "request_id" }` and returns a run with HTTP 201.
- `GET /learning/missions/{id}` returns the saved public run.
- `POST /learning/missions/{id}/actions` takes `{ "action", "expected_revision", "request_id" }` and returns the changed public run.

Actions:

```ts
type MissionAction =
  | { type: 'choose'; choice_id: string }
  | { type: 'submit_activity'; checkpoint_id: string; activity_run_id: string }
  | { type: 'pause' | 'resume' | 'end' }
```

To answer a checkpoint, first submit `checkpoint.activity` through the existing activity actions route. Then post `submit_activity` with the mission checkpoint ID and that activity ID. Keep mission and activity revisions separate. A mission action does not submit, grade or overwrite an activity answer.

Public types (ActivityRun is the existing activity contract):

```ts
type MissionCatalogItem = {
  catalog_id: string;
  version: 1;
  title: string;
  summary: string;
  topic_tags: string[];
  checkpoint_count: number;
  flawed_answer_exercise: boolean;
  fictional: true;
};
type MissionCheckpoint = {
  id: string;
  title: string;
  situation: string;
} & (
  | { kind: 'choice'; choices: { id: string; text: string }[] }
  | { kind: 'activity'; activity: ActivityRun }
);
type MissionHistory = {
  checkpoint_id: string;
  kind: 'choice' | 'activity';
  consequence: string;
  choice_id?: string;
  choice_text?: string;
  activity_run_id?: string;
  attempt_id?: string;
  outcome?: 'right' | 'wrong' | null;
};
type MissionRun = Omit<MissionCatalogItem, 'version'> & {
  id: string;
  workspace_id: string;
  thread_id: string | null;
  catalog_version: 1;
  state: 'active' | 'paused' | 'completed' | 'ended';
  revision: number;
  unavailable: false;
  checkpoint_index: number;
  checkpoint: MissionCheckpoint | null;
  history: MissionHistory[];
  debrief?: {
    text: string;
    limitations: string;
    selected_next_step: string | null;
    supported_gap: string | null;
    attempt_ids: string[];
  };
};
```

An invalidated run returns an intentionally reduced unavailable projection: identity/workspace/thread/catalog/version/state/revision, `title: "Mission unavailable"`, `fictional: true`, `unavailable: true`, `checkpoint: null`, zero checkpoint count/index, and empty history. Consumers must branch on `unavailable` before accessing optional catalog metadata. Deleted receipt snapshots retain an internal erasure marker and payload hash; replay now returns controlled `not_found` (HTTP 404), rather than a false success with missing resource fields.

Sample start request:

```json
{
  "workspace_id": "synthetic-workspace",
  "thread_id": "synthetic-thread",
  "catalog_id": "service-investigation",
  "request_id": "mission-start-1"
}
```

Sample initial checkpoint (the surrounding run includes catalog metadata, revision 1, active state, and empty history):

```json
{
  "id": "investigate",
  "kind": "choice",
  "title": "Choose an investigation",
  "situation": "Fictional service: requests time out after a deployment. The process still runs. Its temporary diagnostic buffer is not persisted across restarts. What do you do first?",
  "choices": [
    { "id": "inspect", "text": "Preserve the buffer and compare failing and healthy request traces" },
    { "id": "restart", "text": "Restart immediately and call the deployment the cause" }
  ]
}
```

Application composition creates `services.missions` with the existing activity service and exposes `services.companion_visual_enabled`. `GET /threads/{thread_id}/learning-state` adds the latest `board` and `mission`, preserving `activity`, `stuck`, and `learn`. `MissionService.for_thread(ctx, thread_id)` is also available for tools/UI integration. The grouped practice tools and frontend are integrated by the parent workstream, not claimed complete by this backend checkpoint.

## Evidence

The initial focused run produced 19 expected failures for missing mission service/routes before production implementation. It then passed those 19 tests. A subsequent cross-workspace reference test failed because a future checkpoint reference was not checked at creation; validation of all checkpoint references fixed it. A debrief test failed on the missing `supported_gap` field before the bounded outcome-derived field was implemented.

The final combined focused run passed **75 tests in 10.41 seconds**: `tests/test_learning_missions.py` (26), `tests/test_teaching_boards.py`, `tests/test_labs.py`, `tests/test_learning_activity_evidence.py`, and `tests/test_data_lifecycle.py`. Delayed exposure coverage includes both hint and revealed-answer cases. The hint case remains `guided`; the revealed-answer case remains `worked_example`, after a two-day delay and fresh run. Both use server-recorded exposure.

Targeted Ruff checks pass for the mission package, mission tests, and the five shared integration files. Tests use synthetic local data; they verify no model-call rows or activity jobs are created by mission decisions. No full suite, URL-fetch tests, paid calls, staging, or commits were run in this subtask.

Content author checks use Google SRE's troubleshooting chapter, PostgreSQL 18 transaction isolation documentation, and MDN's GET semantics. These support the bounded conceptual claims; they do not validate the fictional outcome as a real-world measurement. The content review fixture is `tests/fixtures/companion/mission_review.json`. The independent reviewer approved the final content and service boundary with no unresolved Critical or Important findings; the fixture records the reviewed content hashes and links `docs/review/2026-10-30-learning-mission-implementation-review.md`.

## Actual limitations

- These three small authored missions are not a general mission generator. Their initial branches rejoin a shared assessment; each full run has three checkpoints.
- Assessment is deterministic multiple choice. This proves local mechanics and the supplied answer-key distinction, not retained understanding or transfer.
- Source invalidation is supported and tested with synthetic supporting material; the built-in catalog itself uses checked external documentation links rather than owner source records.
- Browser accessibility, phone/desktop rendering, API fixture parity, tool entry points, and end-to-end usability remain the parent B4/B5 integration gates.
- No capped live teaching sample or next-day learning observation was performed. Default feature enablement and release acceptance remain governed by the parent workstream.
