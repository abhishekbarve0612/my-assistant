import pytest

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError


@pytest.fixture
def study(tmp_path, clock):
    app = create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"], companion_learning_enabled=True),
        clock=clock,
    )
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "DSA", "workspace")["id"]
    topic = s.maps.adopt_seed(ctx, workspace, "dsa", "map")["nodes"][0]["id"]
    session = s.learn.start(ctx, topic, "learn")
    return s, ctx, workspace, topic, session


def test_stuck_help_is_bounded_and_preserves_lesson_return_point(study):
    s, ctx, _, topic, session = study
    episode = s.stuck.start(
        ctx,
        {"thread_id": session["thread_id"], "topic_id": topic, "message": "I am still confused."},
        "stuck",
    )
    assert episode["reason"] == "unknown" and episode["return_step"] == "warm_up"
    for i in range(2):
        episode = s.stuck.choose(
            ctx, episode["id"], "new_example", episode["revision"], f"choose{i}"
        )
        episode = s.stuck.finish(ctx, episode["id"], "not_yet", episode["revision"], f"finish{i}")
    assert episode["needs_alternative"] and episode["failed_interventions"] == 2
    with pytest.raises(DomainError):
        s.stuck.choose(ctx, episode["id"], "new_example", episode["revision"], "third")
    paused = s.stuck.choose(ctx, episode["id"], "pause", episode["revision"], "pause")
    assert paused["state"] == "paused"
    assert s.learn.for_thread(ctx, session["thread_id"])["step"] == "warm_up"


def test_episode_and_intervention_are_idempotent_and_scope_checked(study):
    s, ctx, workspace, topic, session = study
    body = {"thread_id": session["thread_id"], "message": "Too large", "reason": "too_large"}
    first = s.stuck.start(ctx, body, "stuck")
    assert s.stuck.start(ctx, body, "stuck") == first
    other_ws = s.workspaces.create(ctx, "Other", "other")["id"]
    other_topic = s.maps.adopt_seed(ctx, other_ws, "dsa", "other-map")["nodes"][0]["id"]
    with pytest.raises(DomainError):
        s.stuck.start(ctx, {**body, "topic_id": other_topic}, "bad")
    chosen = s.stuck.choose(ctx, first["id"], "smaller_step", first["revision"], "choose")
    assert chosen["workspace_id"] == workspace
    assert s.stuck.choose(ctx, first["id"], "smaller_step", first["revision"], "choose") == chosen


def test_learn_check_requires_its_own_persisted_submission(study):
    s, ctx, workspace, topic, session = study
    from test_learning_activity_evidence import spec

    thread = session["thread_id"]
    s.learn.finish_step(ctx, thread, "warm_up")
    check = s.learn.finish_step(ctx, thread, "explain")
    run = s.activities.create(ctx, workspace, {**spec(topic), "thread_id": thread}, "activity")
    wrong_session = s.learn.start(ctx, topic, "another-learn")
    s.learn.finish_step(ctx, wrong_session["thread_id"], "warm_up")
    other_check = s.learn.finish_step(ctx, wrong_session["thread_id"], "explain")
    submitted = s.activities.act(ctx, run["id"], {"type": "submit", "value": "a"}, 1, "answer")
    with pytest.raises(DomainError):
        s.learn.finish_step(
            ctx,
            wrong_session["thread_id"],
            "check",
            outcome="right",
            activity_run_id=run["id"],
            checkpoint_id=other_check["checkpoint_id"],
            expected_revision=other_check["revision"],
            request_id="wrong-session",
        )
    done = s.learn.finish_step(
        ctx,
        thread,
        "check",
        outcome="wrong",
        activity_run_id=run["id"],
        checkpoint_id=check["checkpoint_id"],
        expected_revision=check["revision"],
        request_id="checked",
    )
    assert done["step"] == "wrap"  # stored right assessment wins over model-provided wrong
    replay = s.learn.finish_step(
        ctx,
        thread,
        "check",
        outcome="wrong",
        activity_run_id=run["id"],
        checkpoint_id=check["checkpoint_id"],
        expected_revision=check["revision"],
        request_id="checked",
    )
    assert replay == done
    with s.learn.db.read() as conn:
        assert (
            conn.execute(
                "SELECT attempt_id FROM learn_checks WHERE session_id = ?", (session["id"],)
            ).fetchone()[0]
            == submitted["attempt_id"]
        )


def test_new_checkpoint_rejects_late_previous_submission(study):
    s, ctx, workspace, topic, session = study
    from test_learning_activity_evidence import spec

    thread = session["thread_id"]
    s.learn.finish_step(ctx, thread, "warm_up")
    check = s.learn.finish_step(ctx, thread, "explain")
    run = s.activities.create(ctx, workspace, {**spec(topic), "thread_id": thread}, "activity")
    s.activities.act(ctx, run["id"], {"type": "submit", "value": "b"}, 1, "answer")
    again = s.learn.finish_step(
        ctx,
        thread,
        "check",
        activity_run_id=run["id"],
        checkpoint_id=check["checkpoint_id"],
        expected_revision=check["revision"],
        request_id="checked",
    )
    next_check = s.learn.finish_step(ctx, thread, "explain")
    assert again["step"] == "explain" and next_check["checkpoint_id"] != check["checkpoint_id"]
    with pytest.raises(DomainError):
        s.learn.finish_step(
            ctx,
            thread,
            "check",
            activity_run_id=run["id"],
            checkpoint_id=next_check["checkpoint_id"],
            expected_revision=next_check["revision"],
            request_id="late",
        )


@pytest.mark.asyncio
async def test_activity_tools_preserve_role_and_actual_answer_boundaries(study):
    from assistant.agent.tools import ToolCall, default_registry

    s, ctx, workspace, topic, session = study
    tools = default_registry(s)
    call = ToolCall(ctx, workspace, "activity-tool", thread_id=session["thread_id"], role="mentor")
    denied = await tools.execute(
        ctx,
        workspace,
        "activity-tool",
        "request_activity",
        {"kind": "choose", "fixture_id": "queue-order"},
        thread_id=session["thread_id"],
        role="mentor",
    )
    assert not denied["ok"]
    call = ToolCall(ctx, workspace, "activity-tool-2", thread_id=session["thread_id"], role="tutor")
    made = await tools.execute(
        ctx,
        workspace,
        "activity-tool-2",
        "request_activity",
        {"kind": "choose", "fixture_id": "queue-order", "topic_id": topic},
        thread_id=session["thread_id"],
        role="tutor",
    )
    assert made["ok"]
    run = made["result"]
    forged = await tools.execute(
        ctx,
        workspace,
        "activity-tool-3",
        "activity_action",
        {"run_id": run["id"], "type": "submit", "value": "fifo", "expected_revision": 1},
        thread_id=session["thread_id"],
        role="tutor",
    )
    assert not forged["ok"]  # no actual owner-message reference exists
