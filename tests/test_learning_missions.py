"""Mission contracts: deterministic fiction, shared assessment, and durable boundaries."""

import asyncio
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError, OwnerContext
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.lifecycle.backup import create_backup, restore_backup
from assistant.sources.models import SourceInput

HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def setup(tmp_path, clock):
    app = create_app(
        Settings(
            data_dir=tmp_path,
            allowed_hosts=["testserver"],
            companion_learning_enabled=True,
            companion_visual_enabled=True,
        ),
        clock=clock,
    )
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Missions", "workspace")["id"]
    topic = s.maps.adopt_seed(ctx, workspace, "dsa", "map")["nodes"][0]["id"]
    thread = s.learn.start(ctx, topic, "learn")["thread_id"]
    return app, s, ctx, workspace, thread


def start(setup, catalog="service-investigation", request="start"):
    _, s, ctx, workspace, thread = setup
    return s.missions.start(ctx, workspace, catalog, request, thread_id=thread)


def act(setup, run, action, request):
    return setup[1].missions.act(setup[2], run["id"], action, run["revision"], request)


def to_activity(setup, run, choice="inspect"):
    return act(setup, run, {"type": "choose", "choice_id": choice}, "choose-" + run["id"])


def submit(setup, run, value="scope"):
    activity = run["checkpoint"]["activity"]
    answered = setup[1].activities.act(
        setup[2],
        activity["id"],
        {"type": "submit", "value": value},
        activity["revision"],
        "answer-" + activity["id"],
    )
    return act(
        setup,
        run,
        {
            "type": "submit_activity",
            "checkpoint_id": run["checkpoint"]["id"],
            "activity_run_id": answered["id"],
        },
        "attach-" + run["id"],
    )


def test_catalog_and_start_hide_future_keys_and_are_idempotent(setup):
    _, s, ctx, _, _ = setup
    catalog = s.missions.catalog(ctx)
    assert {item["catalog_id"] for item in catalog["items"]} == {
        "service-investigation",
        "design-under-constraints",
        "challenge-the-explanation",
    }
    run = start(setup)
    assert run == start(setup)
    assert run["state"] == "active" and run["revision"] == 1 and run["checkpoint_count"] == 3
    assert run["checkpoint"]["id"] == "investigate"
    public = json.dumps([catalog, run])
    for private in ("solution", "rubric", "transition", "checkpoints", "debrief", "scope"):
        assert private not in public
    assert run["fictional"] is True and run["history"] == []


@pytest.mark.parametrize(
    "catalog,choice,reason",
    [
        ("service-investigation", "inspect", "evidence"),
        ("service-investigation", "restart", "lost"),
        ("design-under-constraints", "cache", "stale"),
        ("design-under-constraints", "transaction", "database"),
        ("challenge-the-explanation", "accept", "unsafe"),
        ("challenge-the-explanation", "challenge", "side effect"),
    ],
)
def test_each_authored_opening_branch_has_reasoned_fictional_consequence(
    setup, catalog, choice, reason
):
    run = to_activity(setup, start(setup, catalog), choice)
    assert run["checkpoint"]["kind"] == "activity"
    assert reason in run["history"][-1]["consequence"].lower()
    assert run["history"][-1]["choice_id"] == choice
    assert "revealed_answer" not in run["checkpoint"]["activity"]
    assert run["checkpoint"]["activity"]["hints"] == []
    assert "debrief" not in run
    with setup[1].missions.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
        assert (
            conn.execute("SELECT COUNT(*) FROM jobs WHERE kind LIKE 'activity.%'").fetchone()[0]
            == 0
        )


@pytest.mark.parametrize(
    "catalog,value",
    [
        ("service-investigation", "scope"),
        ("design-under-constraints", "transaction"),
        ("challenge-the-explanation", "post"),
    ],
)
@pytest.mark.parametrize("choice", ["practice", "review"])
def test_completion_records_path_attempt_and_selected_next_step_without_mastery(
    setup, catalog, value, choice
):
    opening = {
        "service-investigation": "inspect",
        "design-under-constraints": "transaction",
        "challenge-the-explanation": "challenge",
    }[catalog]
    run = submit(setup, to_activity(setup, start(setup, catalog), opening), value)
    assert run["checkpoint"]["id"] == "next-step"
    assert run["history"][-1]["attempt_id"]
    run = act(setup, run, {"type": "choose", "choice_id": choice}, "finish")
    assert run["state"] == "completed" and run["checkpoint"] is None
    assert run["debrief"]["selected_next_step"] == choice
    assert len(run["history"]) == 3 and len(run["debrief"]["attempt_ids"]) == 1
    assert "fictional" in run["debrief"]["limitations"].lower()
    assert not {"score", "mastery", "performance"} & run.keys()


def test_checkpoint_attachment_rejects_unsubmitted_foreign_wrong_and_late_activity(setup):
    run = to_activity(setup, start(setup))
    checkpoint = run["checkpoint"]
    action = {
        "type": "submit_activity",
        "checkpoint_id": checkpoint["id"],
        "activity_run_id": checkpoint["activity"]["id"],
    }
    with pytest.raises(DomainError):
        act(setup, run, action, "unsubmitted")
    other = to_activity(setup, start(setup, request="other-start"))
    foreign = {**action, "activity_run_id": other["checkpoint"]["activity"]["id"]}
    with pytest.raises(DomainError):
        act(setup, run, foreign, "foreign")
    with pytest.raises(DomainError):
        act(setup, run, {**action, "checkpoint_id": "investigate"}, "wrong")
    advanced = submit(setup, run)
    with pytest.raises(DomainError):
        act(setup, advanced, action, "late")
    assert setup[1].missions.get(setup[2], run["id"])["revision"] == advanced["revision"]


def test_pause_resume_end_conflicts_and_receipt_replay(setup):
    run = start(setup)
    paused = act(setup, run, {"type": "pause"}, "pause")
    assert paused["state"] == "paused"
    assert act(setup, run, {"type": "pause"}, "pause") == paused
    with pytest.raises(DomainError):
        act(setup, paused, {"type": "choose", "choice_id": "inspect"}, "paused-choice")
    with pytest.raises(DomainError) as error:
        act(setup, run, {"type": "end"}, "stale")
    assert error.value.code == "stale_revision"
    resumed = act(setup, paused, {"type": "resume"}, "resume")
    ended = act(setup, resumed, {"type": "end"}, "end")
    assert ended["state"] == "ended"
    with pytest.raises(DomainError):
        act(setup, ended, {"type": "resume"}, "ended-resume")
    assert setup[1].missions.for_thread(setup[2], setup[4])["id"] == run["id"]


@pytest.mark.parametrize("exposure,assistance", [("hint", "guided"), ("reveal", "worked_example")])
def test_restart_and_delayed_repeat_keep_server_exposure(setup, clock, exposure, assistance):
    first = to_activity(setup, start(setup))
    activity = first["checkpoint"]["activity"]
    setup[1].activities.act(setup[2], activity["id"], {"type": exposure}, 1, "hint")
    act(setup, first, {"type": "end"}, "stop")
    clock.advance(days=2)
    second = to_activity(setup, start(setup, request="restart"))
    run = submit(setup, second)
    with setup[1].missions.db.read() as conn:
        context = conn.execute(
            "SELECT * FROM attempt_contexts WHERE attempt_id = ?",
            (run["history"][-1]["attempt_id"],),
        ).fetchone()
    assert context["assistance"] == assistance
    assert context["assessment"] == "deterministic"


def test_snapshot_survives_catalog_edit_and_flawed_exercise_is_labeled_upfront(setup, monkeypatch):
    from assistant.learning.missions import catalog

    run = start(setup, "challenge-the-explanation")
    assert run["flawed_answer_exercise"] is True
    assert "deliberately flawed" in run["checkpoint"]["situation"].lower()
    monkeypatch.setattr(catalog, "fixture", lambda _: None)
    after = to_activity(setup, run, "challenge")
    assert after["catalog_version"] == 1 and after["checkpoint"]["activity"]["kind"] == "choose"


def test_owner_workspace_scope_and_malformed_actions(setup):
    _, s, ctx, _, thread = setup
    run = start(setup)
    other = s.workspaces.create(ctx, "Other", "other-workspace")["id"]
    with pytest.raises(DomainError):
        s.missions.start(ctx, other, "service-investigation", "cross", thread_id=thread)
    with pytest.raises(DomainError):
        s.missions.get(OwnerContext("stranger", "x"), run["id"])
    for action in (
        {"type": "choose", "choice_id": "missing"},
        {"type": "choose", "choice_id": "inspect", "outcome": "right"},
        {"type": "submit_activity", "checkpoint_id": "x"},
    ):
        with pytest.raises(DomainError):
            act(setup, run, action, "bad-" + json.dumps(action))


def test_mission_routes_capability_gate_and_learning_state(setup):
    app, s, ctx, workspace, thread = setup
    with TestClient(app) as client:
        assert client.get("/api/v1/learning/missions/catalog").status_code == 200
        body = {
            "workspace_id": workspace,
            "thread_id": thread,
            "catalog_id": "service-investigation",
            "request_id": "route-start",
        }
        made = client.post("/api/v1/learning/missions", json=body, headers=HEADERS)
        assert made.status_code == 201
        run = made.json()
        assert client.get(f"/api/v1/learning/missions/{run['id']}").json() == run
        assert client.get(f"/api/v1/threads/{thread}/learning-state").json()["mission"] == run
        bad = client.post(
            f"/api/v1/learning/missions/{run['id']}/actions",
            json={
                "action": {"type": "pause", "outcome": "right"},
                "expected_revision": 1,
                "request_id": "bad",
            },
            headers=HEADERS,
        )
        assert bad.status_code == 422
        app.state.settings.companion_visual_enabled = False
        assert client.get("/api/v1/learning/missions/catalog").status_code == 404
        assert (
            client.post("/api/v1/learning/missions", json=body, headers=HEADERS).status_code == 404
        )


def source_catalog(setup, monkeypatch, *, nested=False):
    from assistant.learning.missions import catalog

    _, s, ctx, workspace, _ = setup
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput(kind="html", name="support.html", data=b"<p>Private supporting material</p>"),
        "support",
    )
    spec = catalog.fixture("service-investigation").model_dump()
    material = [{"kind": "source", "id": source.source_id, "revision": source.revision}]
    if nested:
        spec["checkpoints"][1]["activity"]["source_refs"] = material
    else:
        spec["source_refs"] = material
    original = catalog.fixture
    from assistant.learning.missions.models import MissionSpec

    monkeypatch.setattr(
        catalog,
        "fixture",
        lambda key: (
            MissionSpec.model_validate(spec) if key == "service-investigation" else original(key)
        ),
    )
    return source, spec


def test_start_validates_future_checkpoint_references_in_owner_workspace(setup, monkeypatch):
    _, s, ctx, _, thread = setup
    source, _ = source_catalog(setup, monkeypatch, nested=True)
    other = s.workspaces.create(ctx, "Another workspace", "another")["id"]
    with pytest.raises(DomainError) as error:
        s.missions.start(ctx, other, "service-investigation", "foreign-source")
    assert error.value.code == "invalid"
    with s.missions.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM learning_mission_runs").fetchone()[0] == 0


def test_wrong_answer_stays_wrong_and_cannot_become_execution_checked(setup):
    run = submit(setup, to_activity(setup, start(setup)), "cause")
    assert run["history"][-1]["outcome"] == "wrong"
    with setup[1].missions.db.read() as conn:
        attempt = conn.execute(
            "SELECT a.evidence_type, c.assessment, c.assistance"
            " FROM attempts a JOIN attempt_contexts c ON a.id = c.attempt_id WHERE a.id = ?",
            (run["history"][-1]["attempt_id"],),
        ).fetchone()
    assert attempt["evidence_type"] == "rubric_reviewed"
    assert attempt["assessment"] == "deterministic" and attempt["assistance"] == "independent"


def test_mission_creates_child_activity_atomically_and_replay_never_duplicates(setup, monkeypatch):
    _, s, ctx, _, _ = setup
    run = start(setup)
    original = s.activities.create_in_transaction

    def fail_after_child(*args, **kwargs):
        original(*args, **kwargs)
        raise DomainError("invalid", "Cannot save checkpoint")

    monkeypatch.setattr(s.activities, "create_in_transaction", fail_after_child)
    with pytest.raises(DomainError):
        to_activity(setup, run)
    with s.missions.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM learning_activity_runs").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM learning_mission_events").fetchone()[0] == 0
    assert s.missions.get(ctx, run["id"])["revision"] == 1
    monkeypatch.setattr(s.activities, "create_in_transaction", original)
    made = to_activity(setup, run)
    assert to_activity(setup, run) == made
    with s.missions.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM learning_activity_runs").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM learning_mission_activities").fetchone()[0] == 1


def test_deleted_support_scrubs_snapshot_history_and_old_receipts(setup, monkeypatch):
    _, s, ctx, _, _ = setup
    source, _ = source_catalog(setup, monkeypatch)
    opening = start(setup)
    run = to_activity(setup, opening)
    s.deletions.apply(ctx, "source", source.source_id, "delete-support")
    public = s.missions.get(ctx, run["id"])
    assert public["unavailable"] and public["history"] == [] and public["checkpoint"] is None
    for replay in (lambda: start(setup), lambda: to_activity(setup, opening)):
        with pytest.raises(DomainError) as removed:
            replay()
        assert removed.value.code == "not_found"
    with s.missions.db.read() as conn:
        row = conn.execute(
            "SELECT spec_json FROM learning_mission_runs WHERE id = ?", (run["id"],)
        ).fetchone()
        assert row[0] == "{}"
        assert conn.execute("SELECT COUNT(*) FROM learning_mission_events").fetchone()[0] == 0
    with pytest.raises(DomainError):
        act(setup, public, {"type": "resume"}, "resume-unavailable")


def test_mission_export_restore_and_workspace_cascade(setup):
    app, s, ctx, workspace, _ = setup
    run = to_activity(setup, start(setup))
    export = s.exports.create(ctx, "export")

    async def drain():
        while await run_once(s.jobs, HANDLERS, "test-worker"):
            pass

    asyncio.run(drain())
    with zipfile.ZipFile(s.exports.path(ctx, export.id)) as archive:
        exported = json.loads(archive.read("data/learning_mission_runs.json"))
        links = json.loads(archive.read("data/learning_mission_activities.json"))
    assert (
        exported[0]["id"] == run["id"]
        and links[0]["activity_run_id"] == run["checkpoint"]["activity"]["id"]
    )
    archive = create_backup(app.state.settings)
    s.deletions.apply(ctx, "workspace", workspace, "delete-workspace")
    with pytest.raises(DomainError):
        s.missions.get(ctx, run["id"])
    with s.missions.db.read() as conn:
        for table in (
            "learning_mission_runs",
            "learning_mission_events",
            "learning_mission_activities",
        ):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    restore_backup(app.state.settings, archive)
    restored = create_app(app.state.settings, clock=app.state.clock)
    assert restored.state.services.missions.get(ctx, run["id"]) == run
    with restored.state.db.read() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_debrief_names_only_a_gap_supported_by_the_saved_answer(setup):
    wrong = submit(setup, to_activity(setup, start(setup)), "cause")
    wrong = act(setup, wrong, {"type": "choose", "choice_id": "review"}, "wrong-finish")
    assert "saved answer" in wrong["debrief"]["supported_gap"].lower()
    another = to_activity(setup, start(setup, request="correct-start"))
    correct = submit(setup, another, "scope")
    correct = act(setup, correct, {"type": "choose", "choice_id": "practice"}, "correct-finish")
    assert correct["debrief"]["supported_gap"] is None
