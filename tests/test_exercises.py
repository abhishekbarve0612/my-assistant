"""Exercises (V3 tasks C2 and C4): checked before they're shown, rotating formats, graded
with quotes, and a misconception resolves only after two clean days."""

import itertools

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from v3_support import HEADERS, live, prompt_of, run_jobs, weak_feedback


@pytest.fixture
def app(tmp_path, clock):
    return create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "Java", "w1")["id"]


@pytest.fixture
def models():
    from assistant.agent import jobs as agent_jobs

    agent_jobs.configure({})
    yield agent_jobs
    agent_jobs.configure({})


@pytest.fixture
def misconception(services, ctx, workspace):
    return services.misconceptions.create(
        ctx, workspace, "Expects a HashMap to keep insertion order", "Collections", "m1"
    )


def exercise(fmt="apply", **extra):
    return {
        "format": fmt,
        "prompt": "You store users by id in a map and print them. Which map keeps the order "
        "they signed up in, and why?",
        "hint": "Think about what each map promises about iteration.",
        "expected_answer": "LinkedHashMap, because it keeps insertion order.",
        "rubric": ["Names LinkedHashMap", "Says HashMap makes no order promise"],
        "source_id": "",
        "location_id": "",
        **extra,
    }


def grade(result, quote, kind="good"):
    return {
        "result": result,
        "summary": "Right map, clear reason.",
        "marks": [{"kind": kind, "quote": quote, "message": "That's the point."}],
    }


def test_a_checked_exercise_is_shown_without_its_answer_and_formats_rotate(
    services, app, ctx, clock, misconception, models
):
    model = live(app, clock, ctx, models, exercise("apply"), exercise("spot_mistake"))
    first = services.exercises.request(ctx, "misconception", misconception["id"], "x1")
    assert first["state"] == "preparing" and first["format"] == "apply"
    assert services.misconceptions.get(ctx, misconception["id"])["state"] == "repairing"
    run_jobs(services)
    assert "keep insertion order" in prompt_of(model) and "Format: apply" in prompt_of(model)

    ready = services.exercises.get(ctx, first["id"])
    assert ready["state"] == "ready" and ready["hint"]
    assert ready["expected"] is None  # hidden until answered
    assert ready["rubric"] == ["Names LinkedHashMap", "Says HashMap makes no order promise"]

    second = services.exercises.request(ctx, "misconception", misconception["id"], "x2")
    assert second["format"] == "spot_mistake"
    run_jobs(services)
    assert services.exercises.get(ctx, second["id"])["state"] == "ready"


@pytest.mark.parametrize(
    "bad",
    [
        exercise("explain"),  # not the format asked for
        exercise(prompt="Use a LinkedHashMap, because it keeps insertion order. Why?"),
        exercise(source_id="s1", location_id="nowhere"),
    ],
)
def test_an_exercise_that_fails_a_check_is_never_shown(
    services, app, ctx, clock, misconception, models, bad
):
    live(app, clock, ctx, models, bad)
    made = services.exercises.request(ctx, "misconception", misconception["id"], "x1")
    run_jobs(services)
    after = services.exercises.get(ctx, made["id"])
    assert after["state"] == "rejected" and after["prompt"] == "" and after["problem"]
    with pytest.raises(DomainError):
        services.exercises.answer(ctx, made["id"], "LinkedHashMap", 0, "a1")


def test_without_a_model_it_says_so_and_can_be_tried_again(
    services, app, ctx, clock, misconception, models
):
    made = services.exercises.request(ctx, "misconception", misconception["id"], "x1")
    run_jobs(services)
    assert services.exercises.get(ctx, made["id"])["state"] == "no_model"
    live(app, clock, ctx, models, exercise("apply"))
    services.exercises.retry(ctx, made["id"], "r1")
    run_jobs(services)
    assert services.exercises.get(ctx, made["id"])["state"] == "ready"


def test_an_answer_is_graded_with_quotes_and_becomes_evidence(
    services, app, ctx, clock, misconception, models
):
    live(
        app,
        clock,
        ctx,
        models,
        exercise("apply"),
        grade("correct", "HashMap gives no order"),  # not in the answer: rejected
        grade("correct", "HashMap gives no order"),  # and again in the repair round
        grade("correct", "LinkedHashMap keeps the order"),
    )
    made = services.exercises.request(ctx, "misconception", misconception["id"], "x1")
    run_jobs(services)
    answer = "I'd use a LinkedHashMap keeps the order they were put in."
    answered = services.exercises.answer(ctx, made["id"], answer, 0, "a1")
    assert answered["expected"] == "LinkedHashMap, because it keeps insertion order."
    attempt = services.learning.get_attempt(ctx, answered["attempt_id"])
    assert attempt["evidence_type"] == "artifact_submitted" and attempt["answer"] == answer

    run_jobs(services)
    rejected = services.exercises.get(ctx, made["id"])
    assert rejected["state"] == "answered" and rejected["grade_state"] == "rejected"
    services.exercises.retry(ctx, made["id"], "r1")
    run_jobs(services)
    graded = services.exercises.get(ctx, made["id"])
    assert graded["state"] == "graded" and graded["result"] == "correct"
    assert graded["result_origin"] == "model"
    assert graded["marks"][0]["quote"] == "LinkedHashMap keeps the order"
    progress = services.misconceptions.get(ctx, misconception["id"])["progress"]
    assert progress == {"fixed_days": 1, "needed_days": 2, "last_result": "correct"}

    # Feedback on an exercise is not fed back in as a new weak point.
    with app.state.db.read() as conn:
        from assistant.learning.misconceptions import weak_points

        assert weak_points(conn, ctx, misconception["workspace_id"], clock) == []


_COUNT = itertools.count()


def answer_and_mark(services, ctx, misconception, result, hints=0):
    n = next(_COUNT)
    made = services.exercises.request(
        ctx, "misconception", misconception["id"], f"t{n}", teach_back=True
    )
    services.exercises.answer(ctx, made["id"], "My explanation.", hints, f"a{n}")
    run_jobs(services)  # no model: the check waits for him
    return services.exercises.self_grade(ctx, made["id"], result, f"g{n}")


def test_two_clean_days_resolve_it_and_a_wrong_answer_starts_again(
    services, ctx, clock, misconception, models
):
    marked = answer_and_mark(services, ctx, misconception, "correct")
    assert marked["result_origin"] == "owner" and marked["format"] == "teach_back"
    answer_and_mark(services, ctx, misconception, "correct")  # same day: still one day
    assert services.misconceptions.get(ctx, misconception["id"])["state"] == "repairing"

    clock.advance(days=1)
    answer_and_mark(services, ctx, misconception, "correct", hints=1)  # hinted: doesn't count
    assert services.misconceptions.get(ctx, misconception["id"])["progress"]["fixed_days"] == 1
    answer_and_mark(services, ctx, misconception, "wrong")
    after = services.misconceptions.get(ctx, misconception["id"])
    assert after["state"] == "open" and after["progress"]["fixed_days"] == 0

    answer_and_mark(services, ctx, misconception, "correct")
    clock.advance(days=1)
    answer_and_mark(services, ctx, misconception, "correct")
    done = services.misconceptions.get(ctx, misconception["id"])
    assert done["state"] == "resolved" and done["resolved_at"]
    with pytest.raises(DomainError):
        services.exercises.request(ctx, "misconception", misconception["id"], "late")


def test_recall_items_get_exercises_and_the_daily_limit_holds(
    app, services, ctx, clock, workspace, models
):
    (item,) = services.recall.propose(
        ctx,
        workspace,
        [{"question": "What does LinkedHashMap keep?", "answer_hint": "Insertion order."}],
        {"kind": "attempt", "id": weak_feedback(app, ctx, clock, workspace, "q", "a", "f")[0]},
        "p1",
    )
    services.recall.accept(ctx, item.id, "acc")
    client = TestClient(app)
    first = client.post(
        f"/api/v1/recall-items/{item.id}/exercises", json={"request_id": "e1"}, headers=HEADERS
    )
    assert first.status_code == 201 and first.json()["format"] == "explain"
    for n in range(2, 7):
        client.post(
            f"/api/v1/recall-items/{item.id}/exercises", json={"request_id": f"e{n}"},
            headers=HEADERS,
        )  # fmt: skip
    seventh = client.post(
        f"/api/v1/recall-items/{item.id}/exercises", json={"request_id": "e7"}, headers=HEADERS
    )
    assert seventh.status_code == 409
    listed = client.get(f"/api/v1/workspaces/{workspace}/exercises?recall_item_id={item.id}")
    formats = [e["format"] for e in reversed(listed.json()["items"])]
    assert formats == ["explain", "apply", "spot_mistake", "compare", "explain", "apply"]
