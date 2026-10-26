"""Interview feedback (V2 task B10): rubric scores with quotes, checked in code, stored as
rubric_reviewed attempts with disputes and recall proposals."""

import asyncio
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once

HEADERS = {"X-Assistant-Request": "1"}
DSA = ["approach", "correctness", "complexity", "edge_cases", "communication"]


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
    texts = ["Reverse a singly linked list", "Find the middle node of a linked list"]
    return [
        bank.add(ctx, text=t, kind="dsa", topic="Linked lists", request_id=f"q{n}")["id"]
        for n, t in enumerate(texts)
    ]


@pytest.fixture
def models():
    from assistant.agent import jobs as agent_jobs

    yield agent_jobs
    agent_jobs.configure({})


def live(app, clock, ctx, agent_jobs, *replies):
    from model_fakes import DONE, GatedModel, set_budget, text, usage

    set_budget(app.state.db, clock, ctx)
    calls = [[text(json.dumps(r)), usage(900, 300), DONE] for r in replies]
    model = GatedModel(*calls, paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    return model


def say(app, ctx, session, owner_text, interviewer_text="Go on."):
    """One finished exchange in the interview thread, written directly."""
    db = app.state.db
    with db.write() as conn:
        last = conn.execute(
            "SELECT COALESCE(MAX(ordinal), 0) FROM messages WHERE thread_id = ?",
            (session["thread_id"],),
        ).fetchone()[0]
        turn, user, reply = uuid.uuid4().hex, uuid.uuid4().hex, uuid.uuid4().hex
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " user_message_id, assistant_message_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'interviewer', 'completed', ?, ?, '2026-10-22T04:30:00Z')",
            (turn, ctx.owner_id, session["thread_id"], session["workspace_id"], turn, user, reply),
        )
        for ordinal, (mid, role, body) in enumerate(
            [(user, "user", owner_text), (reply, "assistant", interviewer_text)], start=last + 1
        ):
            conn.execute(
                "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                " state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'complete',"
                " '2026-10-22T04:30:00Z')",
                (mid, ctx.owner_id, session["thread_id"], turn, ordinal, role, body),
            )


def run_jobs(services) -> None:
    async def drain():
        while await run_once(services.jobs, HANDLERS, "test-worker"):
            pass

    asyncio.run(drain())


def scores(question_id, values, quote, gap="Did not state the space cost.", **extra):
    return {
        "question_id": question_id,
        "summary": "A clear iterative approach.",
        "gap": gap,
        "recall_question": extra.get("recall_question", ""),
        "recall_answer_hint": extra.get("recall_answer_hint", ""),
        "scores": [
            {
                "dimension": d,
                "score": v,
                "quote": quote,
                "quote_from": "answer",
                "note": f"{d} note",
            }
            for d, v in zip(DSA, values, strict=True)
        ],
    }


ANSWER_1 = "I would walk the list with prev and cur pointers, flipping each next pointer."


def interview(services, app, ctx, workspace, **extra):
    session = services.interviews.start(ctx, workspace, kind="dsa", request_id="s1", **extra)
    say(app, ctx, session, ANSWER_1)
    return session


def test_an_ended_interview_is_scored_with_quotes_and_becomes_evidence(
    services, app, ctx, workspace, questions, clock, models
):
    session = interview(services, app, ctx, workspace)
    services.interviews.hint(ctx, session["id"], "h1")
    services.interviews.next_question(ctx, session["id"], "n1")
    say(app, ctx, session, "Use a slow and a fast pointer; when fast ends, slow is the middle.")
    services.interviews.end(ctx, session["id"], "e1")
    model = live(
        app,
        clock,
        ctx,
        models,
        {
            "questions": [
                scores(
                    questions[0],
                    [3, 3, 2, 2, 3],
                    "flipping each next pointer",
                    recall_question="What is the space cost of reversing a list in place?",
                    recall_answer_hint="O(1): only a few pointers.",
                ),
                scores(questions[1], [4, 4, 3, 3, 4], "slow is the middle"),
            ]
        },
    )

    assert services.interview_feedback.enqueue_due(ctx) == 1
    assert services.interview_feedback.enqueue_due(ctx) == 0  # already queued
    run_jobs(services)
    assert model.dispatches == 1
    prompt = model.requests[0].messages[0].content[0]["text"]
    assert ANSWER_1 in prompt and "Hints used: 1" in prompt
    assert "edge_cases" in prompt

    report = services.interview_feedback.for_session(ctx, session["id"])
    first, second = report["reviews"]
    assert first["state"] == "ready" and first["question_id"] == questions[0]
    assert [s["dimension"] for s in first["scores"]] == DSA
    assert first["scores"][0]["quote"] == "flipping each next pointer"
    assert first["help"] == {"hints": 1, "clarifications": 0, "help": 0}
    assert second["help"]["hints"] == 0

    attempt = services.learning.get_attempt(ctx, first["attempt_id"])
    assert attempt["evidence_type"] == "rubric_reviewed" and attempt["hints_used"] == 1
    assert ANSWER_1 in attempt["answer"]
    feedback = attempt["feedback"][0]["text"]
    assert "Hints used: 1" in feedback and "space cost" in feedback

    # The gap waits as a recall proposal, and the owner can dispute a score.
    proposed = services.recall.list(ctx, workspace, state="proposed")
    assert [p.question for p in proposed] == [
        "What is the space cost of reversing a list in place?"
    ]
    disputed = services.interview_feedback.dispute_score(
        ctx, first["scores"][2]["id"], "I did say O(1) space.", "d1"
    )
    assert disputed["disputed"] is True
    again = services.interview_feedback.for_session(ctx, session["id"])
    assert again["reviews"][0]["scores"][2]["disputed"] is True


def test_an_unquoted_or_invented_point_rejects_the_review(
    services, app, ctx, workspace, questions, clock, models
):
    session = interview(services, app, ctx, workspace)
    services.interviews.end(ctx, session["id"], "e1")
    live(
        app,
        clock,
        ctx,
        models,
        {"questions": [scores(questions[0], [3, 3, 3, 3, 3], "I used recursion with memo")]},
    )
    services.interview_feedback.enqueue_due(ctx)
    run_jobs(services)
    review = services.interview_feedback.for_session(ctx, session["id"])["reviews"][0]
    assert review["state"] == "rejected" and review["scores"] == []
    assert "not in the transcript" in review["problem"]
    assert review["attempt_id"] is None


def test_dimensions_must_match_the_kind(services, app, ctx, workspace, questions, clock, models):
    session = interview(services, app, ctx, workspace)
    services.interviews.end(ctx, session["id"], "e1")
    wrong = scores(questions[0], [3, 3, 3, 3, 3], "flipping each next pointer")
    wrong["scores"][3]["dimension"] = "scaling"
    live(
        app,
        clock,
        ctx,
        models,
        {"questions": [wrong]},
        {"questions": [wrong]},  # the repair round repeats the mistake
        {"questions": [scores(questions[0], [2, 2, 2, 2, 2], "flipping each next pointer")]},
    )
    services.interview_feedback.enqueue_due(ctx)
    run_jobs(services)
    review = services.interview_feedback.for_session(ctx, session["id"])["reviews"][0]
    assert review["state"] == "rejected"

    # The owner can ask again, and the next answer is stored.
    services.interview_feedback.retry(ctx, session["id"], "again1")
    run_jobs(services)
    review = services.interview_feedback.for_session(ctx, session["id"])["reviews"][0]
    assert review["state"] == "ready" and {s["score"] for s in review["scores"]} == {2}


def test_practice_mode_reviews_each_answer_as_it_moves_on(
    services, app, ctx, workspace, questions, clock, models
):
    session = interview(services, app, ctx, workspace, mode="practice")
    assert services.interview_feedback.enqueue_due(ctx) == 0  # still on the first question
    services.interviews.next_question(ctx, session["id"], "n1")
    model = live(
        app,
        clock,
        ctx,
        models,
        {"questions": [scores(questions[0], [3, 3, 3, 3, 3], "flipping each next pointer")]},
    )
    assert services.interview_feedback.enqueue_due(ctx) == 1
    run_jobs(services)
    report = services.interview_feedback.for_session(ctx, session["id"])
    assert [r["question_id"] for r in report["reviews"]] == [questions[0]]
    sent = model.requests[0].messages[0].content[0]["text"]
    assert "Find the middle node" not in sent  # only the answered question is reviewed


def test_without_a_model_or_an_answer_nothing_is_invented(services, app, ctx, workspace, questions):
    session = interview(services, app, ctx, workspace)
    services.interviews.next_question(ctx, session["id"], "n1")  # second one never answered
    services.interviews.end(ctx, session["id"], "e1")
    services.interview_feedback.enqueue_due(ctx)
    run_jobs(services)
    first, second = services.interview_feedback.for_session(ctx, session["id"])["reviews"]
    assert (first["state"], second["state"]) == ("no_model", "unanswered")
    assert first["scores"] == [] and first["attempt_id"] is None


def test_feedback_through_the_api(app, services, ctx, workspace, questions, clock, models):
    session = interview(services, app, ctx, workspace)
    live(
        app,
        clock,
        ctx,
        models,
        {"questions": [scores(questions[0], [3, 3, 3, 3, 3], "flipping each next pointer")]},
    )
    with TestClient(app) as client:
        ended = client.post(
            f"/api/v1/interview/sessions/{session['id']}/end",
            json={"request_id": "e1"},
            headers=HEADERS,
        )
        assert ended.status_code == 200
        run_jobs(services)
        got = client.get(f"/api/v1/interview/sessions/{session['id']}/feedback").json()
        assert got["reviews"][0]["state"] == "ready"
        score_id = got["reviews"][0]["scores"][0]["id"]
        disputed = client.post(
            f"/api/v1/interview/scores/{score_id}/dispute",
            json={"reason": "That was a typo.", "request_id": "d1"},
            headers=HEADERS,
        )
        assert disputed.status_code == 200 and disputed.json()["disputed"] is True
        with pytest.raises(DomainError):
            services.interview_feedback.dispute_score(ctx, "nope", "x", "d2")
    asyncio.run(services.conversations.aclose())


def test_feedback_is_told_which_answers_were_spoken(
    services, app, ctx, workspace, questions, clock, models
):
    session = interview(services, app, ctx, workspace)
    services.interviews.next_question(ctx, session["id"], "n1")
    say(app, ctx, session, "so um slow and fast pointers and when fast ends slow is the middle")
    with app.state.db.write() as conn:
        # The second answer came from live voice mode.
        conn.execute(
            "UPDATE turns SET spoken = 1 WHERE id = (SELECT turn_id FROM messages"
            " WHERE text LIKE 'so um%')"
        )
    services.interviews.end(ctx, session["id"], "e1")
    model = live(
        app, clock, ctx, models,
        {"questions": [
            scores(questions[0], [3, 3, 2, 2, 3], "flipping each next pointer"),
            scores(questions[1], [4, 4, 3, 3, 4], "slow is the middle"),
        ]},
    )  # fmt: skip
    services.interview_feedback.enqueue_due(ctx)
    run_jobs(services)
    prompt = model.requests[0].messages[0].content[0]["text"]
    first, second = prompt.split('number="2"')
    assert "speech-to-text" not in first
    assert "speech-to-text" in second


def test_spoken_answers_get_delivery_notes_without_a_model(
    services, app, ctx, workspace, questions
):
    session = interview(services, app, ctx, workspace)
    services.interviews.next_question(ctx, session["id"], "n1")
    answer = "so basically you know " * 10 + "slow and fast pointers find the middle " * 12
    say(app, ctx, session, answer)
    with app.state.db.write() as conn:
        conn.execute(
            "UPDATE turns SET spoken = 1, spoken_seconds = 40 WHERE id = (SELECT turn_id"
            " FROM messages WHERE text LIKE 'so basically%')"
        )
    services.interviews.end(ctx, session["id"], "e1")
    found = services.interview_feedback.for_session(ctx, session["id"])["delivery"]
    [question] = found["questions"]
    assert question["number"] == 2 and question["seconds"] == 40
    assert question["pace"] > 175 and question["fillers"]["basically"] == 10
    assert any(note.startswith("Fast") for note in question["notes"])
    assert found["focus"] == ["pace", "filler words"]
