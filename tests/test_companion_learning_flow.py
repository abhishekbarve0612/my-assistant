"""Synthetic owner journeys across API, persisted learning evidence, and note revisions."""

import json

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.learning.activity_catalog import fixture
from assistant.sources.models import SourceInput
from v3_support import run_jobs

HEADERS = {"X-Assistant-Request": "1"}


def post(client, path, body):
    response = client.post("/api/v1" + path, headers=HEADERS, json=body)
    assert response.is_success, response.text
    return response.json()


def action(client, run, value, request_id):
    return post(
        client,
        f"/learning/activities/{run['id']}/actions",
        {
            "action": value,
            "expected_revision": run["revision"],
            "request_id": request_id,
        },
    )


@pytest.fixture
def study(tmp_path, clock):
    settings = Settings(
        data_dir=tmp_path, allowed_hosts=["testserver"], companion_learning_enabled=True
    )
    app = create_app(settings, clock=clock)
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Synthetic queues", "workspace")["id"]
    topic = s.maps.adopt_seed(ctx, workspace, "dsa", "map")["nodes"][0]["id"]
    with s.activities.db.write() as conn:
        conn.execute("UPDATE map_nodes SET title='Queues' WHERE id=?", (topic,))
    session = s.learn.start(ctx, topic, "learn")
    return app, s, ctx, workspace, topic, session


def test_stuck_guided_answer_overlay_fresh_variant_and_next_day_return(study, clock):
    app, s, ctx, workspace, topic, session = study
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput("markdown", "queues.md", b"# Queues\n\nFIFO serves the oldest arrival first."),
        "source",
    )
    note_job = s.notes.make(ctx, workspace, [source.source_id], "note")
    run_jobs(s)
    note = s.library.get_note(ctx, s.jobs.get(ctx, note_job.id).result["note_id"])
    thread = session["thread_id"]
    with TestClient(app) as client:
        episode = post(
            client,
            "/learning/stuck",
            {
                "thread_id": thread,
                "topic_id": topic,
                "message": "I cannot apply first in, first out.",
                "request_id": "stuck",
            },
        )
        chosen = post(
            client,
            f"/learning/stuck/{episode['id']}/intervention",
            {
                "intervention": "new_example",
                "expected_revision": episode["revision"],
                "request_id": "intervention",
            },
        )
        for step in ("warm_up", "explain"):
            current = s.learn.for_thread(ctx, thread)
            post(
                client,
                f"/threads/{thread}/learn/finish",
                {
                    "finished": step,
                    "expected_revision": current["revision"],
                    "request_id": "finish-" + step,
                },
            )
        # Authored setup may supply provenance; the owner HTTP API cannot claim authority.
        run = s.activities.create(
            ctx,
            workspace,
            {
                **fixture("queue-order"),
                "topic_id": topic,
                "thread_id": thread,
                "source_refs": [{"kind": "source", "id": source.source_id}],
            },
            "authored-activity",
        )
        hinted = action(client, run, {"type": "hint"}, "hint")
        answer_body = {"type": "submit", "value": "fifo"}
        answered = action(client, hinted, answer_body, "answer")
        assert action(client, hinted, answer_body, "answer") == answered
        assert answered["feedback"]["outcome"] == "right"
        with app.state.db.read() as conn:
            saved = conn.execute(
                "SELECT * FROM attempts WHERE id=?", (answered["attempt_id"],)
            ).fetchone()
            assert saved["answer"] == "fifo" and saved["hints_used"] == 1
            assert source.source_id in saved["source_refs_json"]
            assert conn.execute("SELECT count(*) FROM attempts").fetchone()[0] == 1
        check = s.learn.for_thread(ctx, thread)
        wrapped = post(
            client,
            f"/threads/{thread}/learn/finish",
            {
                "finished": "check",
                "activity_run_id": run["id"],
                "checkpoint_id": check["checkpoint_id"],
                "expected_revision": check["revision"],
                "request_id": "check",
            },
        )
        assert wrapped["step"] == "wrap"
        post(
            client,
            f"/learning/stuck/{episode['id']}/outcome",
            {
                "outcome": "helped",
                "expected_revision": chosen["revision"],
                "request_id": "helped",
            },
        )
        proposed = post(
            client,
            f"/notes/{note['id']}/learning-overlays",
            {
                "revision_id": note["revision"],
                "anchor_key": "whole",
                "kind": "trap",
                "text": "Trace arrival order before choosing FIFO or LIFO.",
                "supporting_refs": [{"kind": "attempt", "id": answered["attempt_id"]}],
                "request_id": "overlay",
            },
        )
        accepted = post(
            client,
            f"/note-learning-overlays/{proposed['id']}/accept",
            {
                "expected_revision": proposed["revision"],
                "request_id": "accept-overlay",
            },
        )
        suggestion = client.get(f"/api/v1/map-nodes/{topic}/assistance").json()
        assert suggestion["optional"] and suggestion["level"] == "independent"
        assert suggestion["evidence"]["with_help"] == 1
        assert suggestion["evidence"]["independent_in_session"] == 0
        fresh = suggestion["reviewed_variant"]
        assert fresh["id"] == "queue-arrivals"
        next_run = post(
            client,
            "/learning/activities",
            {
                "workspace_id": workspace,
                "topic_id": topic,
                "kind": fresh["kind"],
                "fixture_id": fresh["id"],
                "request_id": "fresh",
            },
        )
        independent = action(client, next_run, {"type": "submit", "value": "mira"}, "independent")
        assert independent["feedback"]["outcome"] == "right"
    clock.advance(days=2)
    restarted = create_app(app.state.settings, clock=clock)
    with TestClient(restarted) as client:
        state = client.get(f"/api/v1/threads/{thread}/learning-state").json()
        assert state["stuck"]["outcome"] == "helped" and state["learn"]["step"] == "wrap"
        result = client.get(f"/api/v1/map-nodes/{topic}/assistance").json()
        assert result["level"] == "revisit"
        assert result["evidence"]["independent_in_session"] == 1
        assert result["evidence"]["delayed"] == 0  # time passing alone is not a delayed attempt
        marks = client.get(
            f"/api/v1/notes/{note['id']}/learning-overlays",
            params={"revision_id": note["revision"]},
        ).json()["items"]
        assert marks[0]["id"] == accepted["id"] and marks[0]["state"] == "accepted"
        again = post(
            client,
            "/learning/activities",
            {
                "workspace_id": workspace,
                "topic_id": topic,
                "kind": "choose",
                "fixture_id": "queue-arrivals",
                "request_id": "later-revisit",
            },
        )
        action(client, again, {"type": "submit", "value": "mira"}, "later-answer")
        assert (
            client.get(f"/api/v1/map-nodes/{topic}/assistance").json()["evidence"]["delayed"] == 1
        )
    append = restarted.state.services.notes.make(
        ctx,
        workspace,
        [source.source_id],
        "append",
        target_note_id=note["id"],
        input_revision=note["revision"],
    )
    run_jobs(restarted.state.services)
    newer = restarted.state.services.library.get_note(
        ctx, s.jobs.get(ctx, append.id).result["note_id"]
    )
    assert newer["revision"] != note["revision"]
    assert (
        restarted.state.services.note_overlays.list(ctx, note["id"], newer["revision"])["items"]
        == []
    )


def test_no_model_then_budget_refusal_preserve_answer_and_allow_authored_recovery(study, clock):
    from assistant.agent import jobs as agent_jobs
    from assistant.usage.service import BudgetService
    from model_fakes import DONE, GatedModel, text

    app, s, ctx, workspace, topic, _ = study
    try:
        agent_jobs.configure({})
        with TestClient(app) as client:
            fallback = post(
                client,
                "/learning/activities",
                {
                    "workspace_id": workspace,
                    "topic_id": topic,
                    "kind": "explain",
                    "request_id": "offline",
                },
            )
            saved = action(
                client,
                fallback,
                {"type": "submit", "value": "FIFO serves arrivals in order."},
                "offline-answer",
            )
            assert saved["review_status"] == "self_review" and saved["feedback"] is None
            model = GatedModel([text("must not dispatch"), DONE], paid=True)
            BudgetService(app.state.db, clock).set_limits(
                ctx, session_microusd=1, day_microusd=1, request_id="tiny-budget"
            )
            agent_jobs.configure({"background": model})
            pending = post(
                client,
                "/learning/activities",
                {
                    "workspace_id": workspace,
                    "topic_id": topic,
                    "kind": "explain",
                    "request_id": "budgeted",
                },
            )
            run_jobs(s)
            refused = client.get(f"/api/v1/learning/activities/{pending['id']}").json()
            assert refused["state"] == "ready" and refused["problem"] and model.dispatches == 0
            assert (
                client.get(f"/api/v1/learning/activities/{saved['id']}").json()["attempt_id"]
                == saved["attempt_id"]
            )
            authored = post(
                client,
                "/learning/activities",
                {
                    "workspace_id": workspace,
                    "topic_id": topic,
                    "kind": "choose",
                    "fixture_id": "queue-order",
                    "request_id": "recovery",
                },
            )
            assert (
                action(client, authored, {"type": "submit", "value": "fifo"}, "recovery-answer")[
                    "feedback"
                ]["outcome"]
                == "right"
            )
            assert model.dispatches == 0
    finally:
        agent_jobs.configure({})


def test_deleted_source_fences_running_review(study):
    from assistant.agent import jobs as agent_jobs
    from assistant.jobs.handlers import HANDLERS
    from model_fakes import GatedModel

    app, s, ctx, workspace, topic, _ = study
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput("markdown", "private.md", b"# Synthetic source\nA private teaching example."),
        "private-source",
    )
    run_jobs(s)
    try:
        agent_jobs.configure({"conversation": GatedModel(paid=True)})
        run = s.activities.create(
            ctx,
            workspace,
            {
                "kind": "explain",
                "prompt": "Private teaching example",
                "solution": "Private answer",
                "rubric": "Private rubric",
                "topic_id": topic,
                "source_refs": [{"kind": "source", "id": source.source_id}],
            },
            "private-activity",
        )
        answered = s.activities.act(
            ctx, run["id"], {"type": "submit", "value": "Private response"}, 1, "private-answer"
        )
        job = s.jobs.claim("late-review")
        assert job.kind == "learning.activity_grade" and job.state == "running"
        s.deletions.apply(ctx, "source", source.source_id, "delete-running-source")
        result = {
            "grade": {"result": "correct", "summary": "Private late feedback", "marks": []},
            "at": app.state.clock.now().isoformat(),
        }
        handler = HANDLERS[job.kind]
        finished = s.jobs.finish(
            job,
            "late-review",
            result,
            publish=handler.publish(job, result),
            revision_of=handler.revision_of(job),
        )
        assert finished.state != "succeeded"
        current = s.activities.get(ctx, run["id"])
        assert current["state"] == "ended" and "Private" not in json.dumps(current)
        with app.state.db.read() as conn:
            assert not conn.execute(
                "SELECT 1 FROM attempt_feedback WHERE attempt_id=?", (answered["attempt_id"],)
            ).fetchone()
    finally:
        agent_jobs.configure({})
