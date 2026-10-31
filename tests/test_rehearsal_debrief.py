"""Opt-in quote-grounded feedback uses the worker, never conversation side effects."""

import json

import pytest

from assistant.agent.policies import OutputRejected, check_output, parse_output, policy
from assistant.jobs.handlers import HANDLERS
from test_communication_rehearsals import finished, start
from test_communication_rehearsals import services as _services

services = _services


async def ended(services, **changes):
    ctx, item = start(services, **changes)
    turn = services.rehearsals.reply(ctx, item["id"], "I need two more days.", 1, "reply")
    await finished(services.conversations, turn["turn_id"])
    item = services.rehearsals.get(ctx, item["id"])
    return ctx, services.rehearsals.finish(ctx, item["id"], item["revision"], "finish")


async def test_explicit_feedback_is_queued_once_and_cancellable(services):
    ctx, item = await ended(services)
    queued = services.rehearsals.request_debrief(ctx, item["id"], item["revision"], "feedback")
    assert queued["state"] == "finished"
    assert queued["debrief"]["status"] == "pending"
    assert (
        services.rehearsals.request_debrief(ctx, item["id"], item["revision"], "feedback") == queued
    )
    cancelled = services.rehearsals.cancel_debrief(ctx, item["id"], queued["revision"], "cancel")
    assert cancelled["debrief"]["status"] == "unavailable"
    assert services.jobs.get(ctx, queued["debrief"]["job_id"]).state == "cancelled"


async def test_feedback_publication_checks_actual_owner_quote(services, monkeypatch):
    from types import SimpleNamespace

    from assistant.jobs.handlers import JobRuntime
    from assistant.mentor import rehearsal_jobs

    ctx, item = await ended(services)
    services.rehearsals.request_debrief(ctx, item["id"], item["revision"], "feedback")

    async def scripted(job, runtime, name, message, **kwargs):
        mid = next(iter(kwargs["inputs"]["messages"]))
        return SimpleNamespace(
            data={
                "status": "ready",
                "message_id": mid,
                "quote": "I need two more days.",
                "observation": "You made a specific request.",
                "alternative": "Could we agree on Friday?",
                "experiment": "Try one clear request.",
                "reason": "",
            }
        )

    monkeypatch.setattr(rehearsal_jobs, "call_policy", scripted)
    job = services.jobs.claim("worker")
    handler = HANDLERS[job.kind]
    result = await handler.run(job, JobRuntime(services.jobs, job, "worker"))
    services.jobs.finish(
        job,
        "worker",
        result,
        publish=handler.publish(job, result),
        revision_of=handler.revision_of(job),
    )
    actual = services.rehearsals.get(ctx, item["id"])
    assert actual["debrief"]["status"] == "ready"
    assert actual["debrief"]["quote"] == "I need two more days."
    assert actual["debrief"]["experiment"] == "Try one clear request."
    assert actual["state"] == "finished"
    with services.rehearsals.db.read() as conn:
        assert conn.execute("SELECT count(*) FROM memory_records").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM reminders").fetchone()[0] == 0


def test_debrief_rejects_fictional_quote_and_listening_action_list():
    p = policy("rehearsal_debrief")
    value = {
        "status": "ready",
        "message_id": "owner",
        "quote": "invented",
        "observation": "clear",
        "alternative": "Say this",
        "experiment": "Do this",
        "reason": "",
    }
    data = parse_output(p, json.dumps(value))
    with pytest.raises(OutputRejected):
        check_output(p, data, {"messages": {"owner": "I need time"}, "support_mode": "listen"})


async def test_cancelled_feedback_cannot_publish_late(services):
    from assistant.mentor.rehearsal_jobs import publish, revision

    ctx, item = await ended(services)
    pending = services.rehearsals.request_debrief(ctx, item["id"], item["revision"], "feedback")
    job = services.jobs.claim("held")
    services.rehearsals.cancel_debrief(ctx, item["id"], pending["revision"], "cancel")
    result = {
        "feedback": {
            "status": "ready",
            "message_id": "fiction",
            "quote": "not said",
            "observation": "incorrect",
            "alternative": "",
            "experiment": "",
            "reason": "",
        }
    }
    services.jobs.finish(
        job, "held", result, publish=publish(job, result), revision_of=revision(job)
    )
    assert services.rehearsals.get(ctx, item["id"])["debrief"]["status"] == "unavailable"


async def test_no_model_feedback_has_explicit_terminal_fallback(services, monkeypatch):
    from assistant.jobs.handlers import JobRuntime
    from assistant.mentor import rehearsal_jobs

    ctx, item = await ended(services, support_mode="listen")
    services.rehearsals.request_debrief(ctx, item["id"], item["revision"], "feedback")

    async def absent(*args, **kwargs):
        return None

    monkeypatch.setattr(rehearsal_jobs, "call_policy", absent)
    job = services.jobs.claim("demo")
    handler = HANDLERS[job.kind]
    result = await handler.run(job, JobRuntime(services.jobs, job, "demo"))
    services.jobs.finish(
        job,
        "demo",
        result,
        publish=handler.publish(job, result),
        revision_of=handler.revision_of(job),
    )
    actual = services.rehearsals.get(ctx, item["id"])
    assert actual["debrief"]["status"] == "unavailable"
    assert actual["debrief"]["experiment"] is None
    assert actual["state"] == "finished"


async def test_deleted_quote_is_not_published(services, monkeypatch):
    from assistant.mentor.rehearsal_jobs import publish, revision

    ctx, item = await ended(services)
    services.rehearsals.request_debrief(ctx, item["id"], item["revision"], "feedback")
    job = services.jobs.claim("held")
    with services.rehearsals.db.write() as conn:
        mid = conn.execute("SELECT user_message_id FROM communication_rehearsal_turns").fetchone()[
            0
        ]
        conn.execute("DELETE FROM messages WHERE id=?", (mid,))
    result = {
        "feedback": {
            "status": "ready",
            "message_id": mid,
            "quote": "I need two more days.",
            "observation": "Specific request",
            "alternative": "",
            "experiment": "",
            "reason": "",
        }
    }
    services.jobs.finish(
        job, "held", result, publish=publish(job, result), revision_of=revision(job)
    )
    assert services.rehearsals.get(ctx, item["id"])["debrief"]["status"] == "unavailable"


async def test_scripted_policy_uses_real_budget_and_worker_path(tmp_path, clock):
    from assistant.agent import jobs as agent_jobs
    from assistant.app import create_app
    from assistant.config import Settings
    from assistant.jobs.worker import run_once
    from v3_support import live

    app = create_app(
        Settings(
            _env_file=None, data_dir=tmp_path, provider_mode="demo", companion_personal_enabled=True
        ),
        clock=clock,
    )
    s = app.state.services
    ctx, item = await ended(s)
    with app.state.db.read() as conn:
        mid = conn.execute("SELECT user_message_id FROM communication_rehearsal_turns").fetchone()[
            0
        ]
    data = {
        "status": "ready",
        "message_id": mid,
        "quote": "I need two more days.",
        "observation": "You named the extra time you need.",
        "alternative": "Could Friday work?",
        "experiment": "Try asking for a specific date.",
        "reason": "",
    }
    try:
        model = live(app, clock, ctx, agent_jobs, data)
        s.rehearsals.request_debrief(ctx, item["id"], item["revision"], "feedback")
        while await run_once(s.jobs, HANDLERS, "test-worker"):
            pass
        actual = s.rehearsals.get(ctx, item["id"])
        assert actual["debrief"]["status"] == "ready"
        assert len(model.requests) == 1
        with app.state.db.read() as conn:
            assert (
                conn.execute(
                    "SELECT count(*) FROM budget_reservations WHERE state='held'"
                ).fetchone()[0]
                == 0
            )
            assert (
                conn.execute("SELECT sum(charged_microusd) FROM budget_reservations").fetchone()[0]
                > 0
            )
    finally:
        agent_jobs.configure({})


async def test_feedback_http_contract_and_lost_response_replay(tmp_path, clock):
    from fastapi.testclient import TestClient

    from assistant.app import create_app
    from assistant.config import Settings

    app = create_app(
        Settings(
            _env_file=None,
            data_dir=tmp_path,
            provider_mode="demo",
            companion_personal_enabled=True,
            allowed_hosts=["testserver"],
        ),
        clock=clock,
    )
    s = app.state.services
    ctx, item = await ended(s)
    client = TestClient(app, headers={"X-Assistant-Request": "1"})
    path = f"/api/v1/me/rehearsals/{item['id']}/feedback"
    body = {"expected_revision": item["revision"], "request_id": "feedback"}
    response = client.post(path, json=body)
    assert response.status_code == 200
    pending = response.json()
    assert pending["debrief"]["status"] == "pending"
    assert client.post(path, json=body).json() == pending
    result = client.post(
        path + "/cancel", json={"expected_revision": pending["revision"], "request_id": "cancel"}
    )
    assert result.status_code == 200
    assert result.json()["debrief"]["status"] == "unavailable"
    assert s.jobs.get(ctx, pending["debrief"]["job_id"]).state == "cancelled"
