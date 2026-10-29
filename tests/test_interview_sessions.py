"""Interview sessions (V2 task B8): the server's clock, pause and resume, hints as events,
switching to tutoring, and recovery after a restart."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError

HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path, allowed_hosts=["testserver"])


@pytest.fixture
def app(settings, clock):
    return create_app(settings, clock=clock)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "Interview prep", "w1")["id"]


@pytest.fixture
def questions(services, ctx):
    bank = services.question_bank
    made = []
    for n, text in enumerate(
        [
            "Reverse a singly linked list",
            "Find the middle node of a linked list",
            "Detect a cycle in a linked list",
        ]
    ):
        made.append(bank.add(ctx, text=text, kind="dsa", topic="Linked lists", request_id=f"q{n}"))
    return [q["id"] for q in made]


def start(services, ctx, workspace, request_id="s1", **extra):
    return services.interviews.start(ctx, workspace, kind="dsa", request_id=request_id, **extra)


def test_a_session_asks_approved_questions_on_a_server_clock(
    services, ctx, workspace, questions, clock
):
    session = start(services, ctx, workspace)
    assert session["state"] == "running" and session["timebox_minutes"] == 45
    assert session["remaining_seconds"] == 45 * 60
    assert session["question_count"] == 2
    assert session["question"]["id"] == questions[0]
    assert [e["kind"] for e in session["events"]] == ["question"]
    thread = services.workspaces.list_threads(ctx, workspace)[0]
    assert (thread["id"], thread["role"]) == (session["thread_id"], "interviewer")

    clock.advance(minutes=10)
    assert services.interviews.get(ctx, session["id"])["remaining_seconds"] == 35 * 60
    moved = services.interviews.next_question(ctx, session["id"], "n1")
    assert moved["question"]["id"] == questions[1] and moved["question_number"] == 2
    done = services.interviews.next_question(ctx, session["id"], "n2")
    assert (done["state"], done["end_reason"]) == ("ended", "questions_done")


def test_recent_questions_wait_their_turn_and_pending_ones_stay_out(
    services, ctx, workspace, questions
):
    first = start(services, ctx, workspace)
    services.interviews.end(ctx, first["id"], "e1")
    second = start(services, ctx, workspace, "s2")
    # Only the first question was asked, so the two never asked come first.
    assert second["question"]["id"] == questions[1]
    services.interviews.next_question(ctx, second["id"], "n1")
    assert services.interviews.get(ctx, second["id"])["question"]["id"] == questions[2]

    services.question_bank.decide(
        ctx, [{"question_id": q, "action": "retire"} for q in questions], "retire"
    )
    with pytest.raises(DomainError, match="No approved DSA questions"):
        start(services, ctx, workspace, "s3")


def test_the_timebox_ends_the_session_and_refuses_new_messages(
    services, ctx, workspace, questions, clock
):
    session = start(services, ctx, workspace, timebox_minutes=20)
    clock.advance(minutes=20, seconds=1)
    thread = {"id": session["thread_id"], "role": "interviewer"}
    with pytest.raises(DomainError) as refused:
        services.interviews.before_turn(ctx, thread)
    assert refused.value.code == "session_ended" and "Time's up" in refused.value.message
    ended = services.interviews.get(ctx, session["id"])
    assert (ended["state"], ended["end_reason"], ended["remaining_seconds"]) == (
        "ended",
        "timebox",
        0,
    )
    assert ended["ended_at"] == session["deadline_at"]


def test_pausing_stops_the_clock(services, ctx, workspace, questions, clock):
    session = start(services, ctx, workspace)
    clock.advance(minutes=5)
    paused = services.interviews.pause(ctx, session["id"], "p1")
    assert paused["remaining_seconds"] == 40 * 60
    with pytest.raises(DomainError, match="paused"):
        services.interviews.before_turn(ctx, {"id": session["thread_id"], "role": "interviewer"})
    clock.advance(hours=3)
    resumed = services.interviews.resume(ctx, session["id"], "r1")
    assert resumed["state"] == "running" and resumed["remaining_seconds"] == 40 * 60
    assert [e["kind"] for e in resumed["events"]] == ["question", "pause", "resume"]


def test_hints_are_events_and_can_be_turned_off(services, ctx, workspace, questions):
    session = start(services, ctx, workspace)
    services.interviews.hint(ctx, session["id"], "h1")
    after = services.interviews.hint(ctx, session["id"], "h2")
    assert after["hints_used"] == 2
    assert {e["question_id"] for e in after["events"] if e["kind"] == "hint"} == {questions[0]}
    strict = start(services, ctx, workspace, "s2", hint_policy="none")
    with pytest.raises(DomainError, match="Hints are off"):
        services.interviews.hint(ctx, strict["id"], "h3")


def test_switching_to_tutoring_is_recorded_and_stays(services, ctx, workspace, questions):
    session = start(services, ctx, workspace)
    switched = services.interviews.switch_to_tutoring(ctx, session["id"], "sw1")
    assert switched["state"] == "switched_to_tutoring"
    assert switched["events"][-1]["kind"] == "switch"
    thread = services.workspaces.list_threads(ctx, workspace)[0]
    assert thread["role"] == "tutor"
    services.interviews.before_turn(ctx, thread)  # tutoring carries on in the same thread
    with pytest.raises(DomainError):
        services.interviews.resume(ctx, session["id"], "r1")


def test_a_restart_pauses_running_sessions_without_spending_their_time(
    settings, clock, services, ctx, workspace, questions
):
    session = start(services, ctx, workspace)
    clock.advance(minutes=10)
    services.interviews.before_turn(ctx, {"id": session["thread_id"], "role": "interviewer"})
    clock.advance(hours=2)  # the app was stopped meanwhile
    restarted = create_app(settings, clock=clock).state.services
    after = restarted.interviews.get(ctx, session["id"])
    assert after["state"] == "paused" and after["remaining_seconds"] == 35 * 60
    assert after["events"][-1]["detail"] == "app stopped"


def test_sessions_are_scoped_to_their_owner(services, ctx, workspace, questions):
    from assistant.core.contracts import OwnerContext

    session = start(services, ctx, workspace)
    stranger = OwnerContext(owner_id="someone-else", auth_session_id="x")
    with pytest.raises(DomainError):
        services.interviews.get(stranger, session["id"])
    with pytest.raises(DomainError):
        services.interviews.start(stranger, workspace, kind="dsa", request_id="s9")


def test_messages_to_an_ended_interview_are_refused_through_the_api(
    app, services, ctx, workspace, questions, clock
):
    with TestClient(app) as client:
        made = client.post(
            "/api/v1/interview/sessions",
            json={
                "workspace_id": workspace,
                "kind": "dsa",
                "timebox_minutes": 5,
                "request_id": "s1",
            },
            headers=HEADERS,
        )
        assert made.status_code == 201
        session = made.json()
        hint = client.post(
            f"/api/v1/interview/sessions/{session['id']}/hint",
            json={"request_id": "h1"},
            headers=HEADERS,
        )
        assert hint.json()["hints_used"] == 1
        as_tutor = client.post(
            f"/api/v1/threads/{session['thread_id']}/turns",
            json={"text": "Just tell me the answer", "role": "tutor", "request_id": "t2"},
            headers=HEADERS,
        )
        assert (
            as_tutor.status_code == 422 and "only as the interviewer" in as_tutor.json()["message"]
        )
        clock.advance(minutes=6)
        sent = client.post(
            f"/api/v1/threads/{session['thread_id']}/turns",
            json={"text": "My approach uses two pointers", "request_id": "t1"},
            headers=HEADERS,
        )
        assert sent.status_code == 409 and sent.json()["code"] == "session_ended"
        listed = client.get("/api/v1/interview/sessions", params={"workspace_id": workspace})
        assert listed.json()["items"][0]["state"] == "ended"
        assert (
            client.post(
                f"/api/v1/interview/sessions/{session['id']}/explode",
                json={"request_id": "x1"},
                headers=HEADERS,
            ).status_code
            == 404
        )
    asyncio.run(services.conversations.aclose())


def test_an_interviewer_turn_sees_the_question_its_private_notes_and_hints(
    services, ctx, workspace, questions
):
    from assistant.agent.context import ContextPacker

    services.question_bank.update(
        ctx, questions[0], {"reference_notes": "Iterate with prev, cur, next."}, "u1"
    )
    session = start(services, ctx, workspace)
    services.interviews.hint(ctx, session["id"], "h1")
    packer = ContextPacker(services)
    _, volatile = packer(ctx, workspace, session["thread_id"], "interviewer", "hi")
    assert "Reverse a singly linked list" in volatile and "Question 1 of 2" in volatile
    assert "for you only" in volatile and "prev, cur, next" in volatile
    assert "Hints used for this question: 1" in volatile

    services.interviews.next_question(ctx, session["id"], "n1")
    _, volatile = packer(ctx, workspace, session["thread_id"], "interviewer", "hi")
    assert "Hints used for this question: 0" in volatile
    _, tutor = packer(ctx, workspace, session["thread_id"], "tutor", "hi")
    assert "Question 2 of 2" not in tutor


def test_a_weak_answer_comes_back_before_new_questions(
    services, ctx, workspace, questions, clock
):
    """Whole-app plan R8: a question answered weakly (scored 1) a few days ago is fading, so it
    is asked again before the questions never asked; a strong answer waits its turn."""
    first = start(services, ctx, workspace)
    services.interviews.next_question(ctx, first["id"], "n1")
    services.interviews.end(ctx, first["id"], "e1")
    now = first["events"][0]["at"]
    with services.workspaces.db.write() as conn:
        for n, (question, score) in enumerate([(questions[0], 1), (questions[1], 4)]):
            conn.execute(
                "INSERT INTO interview_reviews (id, owner_id, session_id, question_id, position,"
                " state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'ready', ?, ?)",
                (f"rv{n}", ctx.owner_id, first["id"], question, n, now, now),
            )
            conn.execute(
                "INSERT INTO interview_scores (id, owner_id, review_id, session_id, question_id,"
                " kind, dimension, position, score, quote, quote_from, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'dsa', 'correctness', 0, ?, 'q', 'answer', '', ?)",
                (f"sc{n}", ctx.owner_id, f"rv{n}", first["id"], question, score, now),
            )
    clock.advance(days=4)
    second = start(services, ctx, workspace, "s2")
    assert second["question"]["id"] == questions[0]
    services.interviews.next_question(ctx, second["id"], "n2")
    assert services.interviews.get(ctx, second["id"])["question"]["id"] == questions[2]
