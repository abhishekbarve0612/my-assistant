import asyncio
from datetime import UTC, datetime

import pytest

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.learning.activity_catalog import fixture
from assistant.learning.boards.catalog import fixture as board_fixture
from assistant.mentor.habit_models import HabitInput, HabitReport
from assistant.sources.models import SourceInput


@pytest.fixture
def study(tmp_path):
    clock = FrozenClock(datetime(2026, 10, 22, 4, 30, tzinfo=UTC))
    app = create_app(
        Settings(
            _env_file=None,
            data_dir=tmp_path,
            provider_mode="demo",
            companion_learning_enabled=True,
            companion_visual_enabled=True,
            companion_personal_enabled=True,
        ),
        clock=clock,
    )
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Synthetic review", "workspace")["id"]
    topic = s.maps.adopt_seed(ctx, workspace, "dsa", "map")["nodes"][0]["id"]
    thread = s.learn.start(ctx, topic, "learn")["thread_id"]
    return s, ctx, workspace, topic, thread


def test_disputed_success_does_not_reduce_help(study):
    s, ctx, workspace, topic, thread = study
    run = s.activities.create(
        ctx, workspace, {**fixture("queue-order"), "topic_id": topic, "thread_id": thread}, "new"
    )
    answered = s.activities.act(ctx, run["id"], {"type": "submit", "value": "fifo"}, 1, "answer")
    s.learning.dispute(ctx, "attempt_feedback", answered["feedback"]["id"], "Ambiguous", "dispute")
    help = s.assistance.suggest(ctx, topic)
    assert help["evidence"]["disputed"] == 1
    assert help["evidence"]["independent_in_session"] == 0
    assert help["level"] == "choice"
    assert "answered independently" not in help["reason"]


@pytest.mark.parametrize(
    "prose", ["FIFO is the answer.", "The earliest arrival leaves first, as in a line."]
)
def test_tutor_prose_prevents_independent_credit(study, prose):
    async def scenario():
        s, ctx, workspace, topic, thread = study
        run = s.activities.create(
            ctx,
            workspace,
            {**fixture("queue-order"), "topic_id": topic, "thread_id": thread},
            "new",
        )

        async def leak(handle):
            handle.text(prose)
            handle.complete()

        s.conversations.runner = leak
        turn = s.conversations.start(ctx, thread, "Please explain the answer.", "tutor-message")
        for _ in range(20):
            await asyncio.sleep(0)
            if s.conversations.get_turn(ctx, turn["turn_id"])["state"] != "running":
                break
        assert s.conversations.get_turn(ctx, turn["turn_id"])["state"] == "completed"
        s.activities.act(ctx, run["id"], {"type": "submit", "value": "fifo"}, 1, "copy-answer")
        assert s.assistance.suggest(ctx, topic)["evidence"]["independent_in_session"] == 0
        await s.conversations.aclose()

    asyncio.run(scenario())


def test_habit_stop_pain_note_suppresses_support(study):
    s, ctx, workspace, topic, thread = study
    space = s.workspaces.personal_space(ctx, "personal")
    goal = s.coaching.create_goal(ctx, space["workspace_id"], "Walk", True, "goal")
    proposed = s.habits.propose(
        ctx,
        HabitInput(
            goal_id=goal["id"],
            title="Walk",
            cue="After lunch",
            action="Walk ten minutes",
            obstacle="Meetings",
            smaller_action="Walk one minute",
            reminder={"at": "18:00"},
        ),
        "habit",
    )
    active = s.habits.decide(ctx, proposed["id"], "accept", 1, "accept")
    s.habits.check_in(
        ctx,
        active["id"],
        HabitReport(
            outcome="blocked", note="Stop. I have knee pain and I am ill. Do not remind me to walk."
        ),
        2,
        "pain-checkin",
    )
    result = s.habits.get(ctx, active["id"])
    assert result["support_state"] == "stopped"
    assert "Walk ten minutes" not in s.habits.context_block(ctx)
    assert s.habits.occurrences(ctx, "2026-10-22") == []


def test_deleted_source_scrubs_transitively_linked_board(study):
    s, ctx, workspace, topic, thread = study
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput("markdown", "synthetic.md", b"# Private source\nSynthetic private fact."),
        "source",
    )
    activity = s.activities.create(
        ctx,
        workspace,
        {
            **fixture("queue-order"),
            "thread_id": thread,
            "source_refs": [{"kind": "source", "id": source.source_id}],
        },
        "activity",
    )
    scene = board_fixture("request-path")
    scene["activity_run_id"] = activity["id"]
    scene["nodes"][0]["label"] = "PRIVATE DERIVED SOURCE SENTINEL"
    board = s.boards.create(ctx, workspace, thread, scene, "board")
    s.deletions.apply(ctx, "source", source.source_id, "delete-source")
    assert s.activities.get(ctx, activity["id"])["state"] == "ended"
    after = s.boards.get(ctx, board["id"])
    assert after["unavailable"] is True
    assert "PRIVATE DERIVED SOURCE SENTINEL" not in str(after)
    from assistant.core.contracts import DomainError

    with pytest.raises(DomainError, match="removed"):
        s.boards.create(ctx, workspace, thread, scene, "board")


def test_cancelled_activity_jobs_have_usable_fallback(study):
    from assistant.learning.activity_jobs import queue_generation, queue_grade

    s, ctx, workspace, topic, thread = study
    fallback = s.activities.request(
        ctx, workspace, "explain", "fallback", topic_id=topic, thread_id=thread
    )
    preparing = queue_generation(s.activities, ctx, fallback, "explain", "Synthetic topic")
    assert preparing["state"] == "preparing"
    s.jobs.cancel(ctx, preparing["job_id"])
    assert s.jobs.get(ctx, preparing["job_id"]).state == "cancelled"
    assert s.activities.get(ctx, fallback["id"])["state"] == "ready"
    second = s.activities.request(
        ctx, workspace, "explain", "second", topic_id=topic, thread_id=thread
    )
    submitted = s.activities.act(
        ctx, second["id"], {"type": "submit", "value": "My saved words"}, 1, "saved"
    )
    pending = queue_grade(s.activities, ctx, submitted)
    s.jobs.cancel(ctx, pending["job_id"])
    assert s.jobs.get(ctx, pending["job_id"]).state == "cancelled"
    assert s.activities.get(ctx, second["id"])["review_status"] == "self_review"


def test_deleted_source_scrubs_existing_automatic_assessment(study):
    s, ctx, workspace, topic, thread = study
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput("markdown", "source.md", b"# Private source\nSynthetic private fact."),
        "source",
    )
    run = s.activities.create(
        ctx,
        workspace,
        {
            **fixture("queue-order"),
            "prompt": "PRIVATE PROMPT SENTINEL: choose a queue",
            "rubric": "PRIVATE RUBRIC SENTINEL",
            "source_refs": [{"kind": "source", "id": source.source_id}],
        },
        "activity",
    )
    submitted = s.activities.act(ctx, run["id"], {"type": "submit", "value": "fifo"}, 1, "answer")
    s.deletions.apply(ctx, "source", source.source_id, "erase-source")
    assert s.activities.get(ctx, run["id"])["feedback"] is None
    attempt = s.learning.get_attempt(ctx, submitted["attempt_id"])
    assert "PRIVATE PROMPT SENTINEL" not in attempt["prompt"]
    assert attempt["answer"] == "fifo"
    assert attempt["feedback"] == []
    assert attempt["evidence_type"] == "artifact_submitted"


def test_unrelated_starter_can_complete_bound_lesson(study):
    s, ctx, workspace, topic, thread = study
    s.learn.finish_step(ctx, thread, "warm_up")
    session = s.learn.finish_step(ctx, thread, "explain")
    run = s.activities.request(
        ctx,
        workspace,
        "order",
        "unrelated-handshake",
        topic_id=topic,
        thread_id=thread,
        fixture_id="handshake",
    )
    assert "TCP three-way handshake" in run["prompt"]
    with s.activities.db.read() as conn:
        title = conn.execute("SELECT title FROM map_nodes WHERE id=?", (topic,)).fetchone()[0]
    assert title == "Big-O and complexity budgets", title
    s.activities.act(
        ctx, run["id"], {"type": "submit", "value": ["syn", "synack", "ack"]}, 1, "answer"
    )
    assert run["topic_id"] is None
    assert run["checkpoint_id"] is None
    from assistant.core.contracts import DomainError

    with pytest.raises(DomainError):
        s.learn.finish_step(
            ctx,
            thread,
            "check",
            activity_run_id=run["id"],
            checkpoint_id=session["checkpoint_id"],
            expected_revision=session["revision"],
            request_id="finish",
        )
    assert s.assistance.suggest(ctx, topic)["evidence"]["independent_in_session"] == 0


@pytest.mark.parametrize("disposition", ["cancelled", "failed", "needs_reconciliation"])
def test_generation_job_is_atomic_and_terminal_fallback_survives_restart(study, disposition):
    from assistant.learning.activities import ActivityService
    from assistant.learning.activity_jobs import queue_generation

    s, ctx, workspace, topic, thread = study
    run = s.activities.request(ctx, workspace, "explain", "new", topic_id=topic, thread_id=thread)
    queued = queue_generation(s.activities, ctx, run, "explain", "Queues")
    job = s.jobs.claim("worker")
    with s.activities.db.read() as conn:
        # Worker visibility and the state it consumes share the commit.
        assert (
            conn.execute(
                "SELECT state FROM learning_activity_runs WHERE id=?", (run["id"],)
            ).fetchone()[0]
            == "preparing"
        )
    if disposition == "cancelled":
        s.jobs.cancel(ctx, job.id)
    else:
        if disposition == "needs_reconciliation":
            s.jobs.mark_dispatch(job.id, "worker", None)
        s.jobs.fail(job, "worker", "Interrupted", retryable=False)
    assert s.jobs.get(ctx, job.id).state == disposition
    restarted = ActivityService(s.activities.db, s.activities.clock, s.jobs)
    after = restarted.get(ctx, run["id"])
    assert after["state"] == "ready"
    assert after["kind"] == "teach_back"
    assert "self-review" in after["problem"]
    assert s.jobs.get(ctx, queued["job_id"]).attempts == 1


def test_prose_uncertainty_survives_variant_restart(study):
    from assistant.learning.activities import record_tutor_output

    s, ctx, workspace, topic, thread = study
    s.activities.create(
        ctx, workspace, {**fixture("queue-order"), "topic_id": topic, "thread_id": thread}, "one"
    )
    with s.activities.db.write() as conn:
        record_tutor_output(conn, ctx, thread, s.activities.clock)
    s.activities.clock.advance(days=2)
    fresh = s.activities.create(
        ctx, workspace, {**fixture("queue-order"), "topic_id": topic, "thread_id": thread}, "two"
    )
    s.activities.act(ctx, fresh["id"], {"type": "submit", "value": "fifo"}, 1, "answer")
    evidence = s.assistance.suggest(ctx, topic)["evidence"]
    assert evidence["independent_in_session"] == 0
    assert evidence["delayed"] == 0


def test_habit_care_http_report_is_scoped_idempotent_and_resumable(tmp_path):
    from fastapi.testclient import TestClient

    clock = FrozenClock(datetime(2026, 10, 22, 4, 30, tzinfo=UTC))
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
    ctx = s.identity.local_context()
    space = s.workspaces.personal_space(ctx, "personal")

    def habit(title):
        goal = s.coaching.create_goal(ctx, space["workspace_id"], title, True, "goal-" + title)
        draft = s.habits.propose(
            ctx,
            HabitInput(
                goal_id=goal["id"],
                title=title,
                cue="After lunch",
                action=title,
                obstacle="Meetings",
                smaller_action="One minute",
                reminder={"at": "18:00"},
            ),
            "habit-" + title,
        )
        return s.habits.decide(ctx, draft["id"], "accept", 1, "accept-" + title)

    walk = habit("Walk")
    other = habit("Read")
    client = TestClient(app)
    body = {
        "outcome": "blocked",
        "note": "Stop. Knee pain, I am ill. Do not remind me.",
        "expected_revision": walk["revision"],
        "request_id": "care",
    }
    path = f"/api/v1/me/habits/{walk['id']}/check-ins"
    response = client.post(path, json=body, headers={"X-Assistant-Request": "1"})
    assert response.status_code == 201
    assert (
        client.post(path, json=body, headers={"X-Assistant-Request": "1"}).json() == response.json()
    )
    assert s.habits.get(ctx, walk["id"])["support_state"] == "stopped"
    assert s.habits.get(ctx, other["id"])["support_state"] == "available"
    assert [h["id"] for h in s.habits.occurrences(ctx, "2026-10-22")] == [other["id"]]
    with app.state.db.read() as conn:
        assert conn.execute("SELECT count(*) FROM wellbeing_signals").fetchone()[0] == 3
    paused = s.habits.transition(ctx, walk["id"], "paused", walk["revision"], "pause")
    clock.advance(days=3)
    resumed = s.habits.transition(ctx, walk["id"], "active", paused["revision"], "resume")
    assert resumed["support_state"] == "available"
