import json

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.learning.activities import ActivityService

HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def app(tmp_path, clock):
    return create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"], companion_learning_enabled=True),
        clock=clock,
    )


def test_capabilities_default_off_and_visual_requires_learning(tmp_path):
    from pydantic import ValidationError

    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    client = TestClient(app)
    assert client.get("/api/v1/learning/companion-capabilities").json() == {
        "learning": False,
        "visual": False,
        "personal": False,
    }
    assert client.get("/api/v1/learning/activity-catalog").status_code == 404
    with pytest.raises(ValidationError):
        Settings(companion_visual_enabled=True)


def test_api_never_accepts_authority_or_discloses_answer(app):
    client = TestClient(app)
    ctx = app.state.services.identity.local_context()
    workspace = app.state.services.workspaces.create(ctx, "Queues", "ws")["id"]
    body = {
        "workspace_id": workspace,
        "kind": "choose",
        "fixture_id": "queue-order",
        "request_id": "create",
    }
    url = "/api/v1/learning/activities"
    assert client.post(url, json={**body, "reviewed": True}, headers=HEADERS).status_code == 422
    created = client.post(url, json=body, headers=HEADERS)
    assert created.status_code == 201
    run = created.json()
    assert "solution" not in run and "revealed_answer" not in run
    assert "rubric" not in run and "task_family" not in run
    assert client.post(url, json=body, headers=HEADERS).json()["id"] == run["id"]
    answer_url = f"{url}/{run['id']}/actions"
    answered = client.post(
        answer_url,
        headers=HEADERS,
        json={
            "action": {"type": "submit", "value": "fifo"},
            "expected_revision": run["revision"],
            "request_id": "answer",
        },
    )
    assert answered.status_code == 200 and answered.json()["feedback"]["outcome"] == "right"


def test_catalog_has_checked_content_across_subjects_and_all_formats(app):
    rows = TestClient(app).get("/api/v1/learning/activity-catalog").json()["items"]
    assert len(rows) >= 6
    assert {r["kind"] for r in rows} == {
        "choose",
        "order",
        "predict",
        "spot_mistake",
        "explain",
        "compare",
        "complete_diagram",
        "teach_back",
    }
    assert all("solution" not in r for r in rows)


def test_no_model_topic_fallback_is_honest_and_resumable(app):
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Ecology", "ws")["id"]
    proposed = s.maps.adopt_seed(ctx, workspace, "dsa", "map")
    topic = proposed["nodes"][0]["id"]
    run = s.activities.request(ctx, workspace, "explain", "activity", topic_id=topic)
    assert "teach" in run["prompt"].lower() or "explain" in run["prompt"].lower()
    answer = s.activities.act(
        ctx, run["id"], {"type": "submit", "value": "My explanation"}, run["revision"], "answer"
    )
    assert answer["review_status"] == "self_review" and answer["feedback"] is None
    assert s.activities.get(ctx, run["id"])["attempt_id"] == answer["attempt_id"]


def test_reads_do_not_queue_or_dispatch_model_work(app):
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Queues", "ws")["id"]
    run = s.activities.request(ctx, workspace, "choose", "activity", fixture_id="queue-order")
    with app.state.db.read() as conn:
        before = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    for _ in range(3):
        s.activities.get(ctx, run["id"])
    with app.state.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == before


@pytest.mark.parametrize(
    "change",
    [
        {"choices": [{"id": "a", "text": "same"}, {"id": "a", "text": "same"}]},
        {"solution": "missing"},
        {"unexpected": "authority"},
    ],
)
def test_invalid_private_spec_is_rejected(db, clock, owner, change):
    from test_learning_activity_evidence import spec

    with pytest.raises(DomainError):
        ActivityService(db, clock).create(owner, "workspace-a", {**spec(), **change}, "bad")


def test_unreviewed_key_is_not_a_deterministic_grade(db, clock, owner):
    from test_learning_activity_evidence import spec

    s = ActivityService(db, clock)
    run = s.create(owner, "workspace-a", {**spec(), "reviewed": False}, "create")
    answered = s.act(owner, run["id"], {"type": "submit", "value": "a"}, 1, "answer")
    assert answered["feedback"] is None and answered["review_status"] == "self_review"
    with db.read() as conn:
        assert json.loads(
            conn.execute("SELECT spec_json FROM learning_activity_runs").fetchone()[0]
        )


def test_generated_activity_is_checked_and_graded_with_actual_answer(app):
    from assistant.agent import jobs as agent_jobs
    from v3_support import live, run_jobs

    s = app.state.services
    ctx = s.identity.local_context()
    clock = app.state.clock
    workspace = s.workspaces.create(ctx, "Queues", "ws")["id"]
    generated = {
        "kind": "explain",
        "prompt": "Explain how a queue preserves arrival order.",
        "solution_json": json.dumps("A queue removes the first arrival first."),
        "rubric": "States insertion and removal order.",
        "hints": ["Consider the oldest arrival."],
        "choices": [],
        "items": [],
        "nodes": [],
        "edges": [],
        "unit": "",
        "source_id": "",
        "location_id": "",
    }
    grade = {
        "result": "correct",
        "summary": "You described FIFO order.",
        "marks": [{"kind": "good", "quote": "first arrival", "message": "Correct order."}],
    }
    try:
        live(app, clock, ctx, agent_jobs, generated, grade)
        run = s.activities.request(ctx, workspace, "explain", "generated")
        assert run["state"] == "preparing"
        run_jobs(s)
        ready = s.activities.get(ctx, run["id"])
        assert ready["state"] == "ready" and ready["kind"] == "explain"
        replayed = s.activities.request(ctx, workspace, "explain", "generated")
        assert replayed["state"] == "ready" and replayed["prompt"] == ready["prompt"]
        submitted = s.activities.act(
            ctx,
            ready["id"],
            {"type": "submit", "value": "The first arrival leaves first."},
            ready["revision"],
            "answer",
        )
        assert submitted["review_status"] == "pending"
        run_jobs(s)
        done = s.activities.get(ctx, run["id"])
        assert done["feedback"]["origin"] == "model" and done["feedback"]["outcome"] == "right"
    finally:
        agent_jobs.configure({})


def test_activity_policy_rejects_wrong_format_and_invented_source():
    from assistant.agent.policies import check_output, policy
    from assistant.core.contracts import DomainError

    data = {
        "kind": "explain",
        "prompt": "Explain the effect.",
        "solution_json": '"An effect"',
        "rubric": "Explains why.",
        "hints": [],
        "choices": [],
        "items": [],
        "nodes": [],
        "edges": [],
        "unit": "",
        "source_id": "invented",
        "location_id": "missing",
    }
    with pytest.raises(DomainError):
        check_output(policy("activity"), data, {"kind": "order", "citable": []})


def test_deleted_supporting_source_invalidates_activity_and_its_replay(app):
    from assistant.sources.models import SourceInput

    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Sources", "ws")["id"]
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput("markdown", "private.md", b"# Old teaching material\nSecret example."),
        "source",
    )
    spec = {
        "kind": "explain",
        "prompt": "Secret example from the source",
        "solution": "Secret reference",
        "rubric": "Secret rubric",
        "source_refs": [{"kind": "source", "id": source.source_id}],
    }
    run = s.activities.create(ctx, workspace, spec, "create")
    s.deletions.apply(ctx, "source", source.source_id, "delete")
    saved = s.activities.get(ctx, run["id"])
    assert saved["state"] == "ended" and "Secret" not in json.dumps(saved)
    assert saved["revision"] > run["revision"]
    with pytest.raises(DomainError) as removed:
        s.activities.create(ctx, workspace, spec, "create")
    assert removed.value.code == "not_found"


def test_fallback_request_identity_includes_the_requested_format(app):
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "No model", "ws")["id"]
    s.activities.request(ctx, workspace, "explain", "request")
    with pytest.raises(DomainError, match="different change"):
        s.activities.request(ctx, workspace, "order", "request")
