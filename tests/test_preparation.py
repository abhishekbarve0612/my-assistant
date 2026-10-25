"""Bounded background preparation (V3 task F1): at most two a day, only for active goals with
work coming up, and cancelled before it spends anything when its inputs changed."""

import uuid

import pytest

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.config import Settings
from assistant.sources.models import SourceInput
from v3_support import live, run_jobs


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


def goal(services, ctx, workspace, title="Pass the Java interview"):
    return services.coaching.create_goal(ctx, workspace, title, False, uuid.uuid4().hex)


def work(services, ctx, workspace, goal_id, title):
    draft = ActionDraft(
        kind="todo", goal_id=goal_id, title=title, reason="Coming up.", minutes=20,
        finish_condition="Done.", smaller_version=None, origin_message_id=None,
    )  # fmt: skip
    return services.coaching.create(ctx, workspace, draft, uuid.uuid4().hex)


def source(services, ctx, workspace, name, text):
    data = SourceInput("text", name, text.encode())
    services.sources.ingest(ctx, workspace, data, uuid.uuid4().hex)


def test_a_reference_from_his_library_is_prepared_for_upcoming_work(
    services, ctx, workspace, models
):
    source(services, ctx, workspace, "Maps", "A LinkedHashMap keeps insertion order.\n")
    g = goal(services, ctx, workspace)
    work(services, ctx, workspace, g["id"], "LinkedHashMap insertion order")
    made = services.preparation.tick(ctx)
    assert made["kind"] == "reference" and made["state"] == "queued"
    run_jobs(services)
    (card,) = services.preparation.ready(ctx)
    assert card["result"]["title"] == "Maps" and "insertion order" in card["result"]["excerpt"]
    hit = services.retrieval.search(ctx, workspace, "LinkedHashMap insertion order", 3)[0]
    assert card["result"]["source_id"] == hit.source_id
    assert card["result"]["location_id"] == hit.location_id
    assert card["result"]["revision"] == hit.revision
    assert card["goal_title"] == "Pass the Java interview"
    services.preparation.dismiss(ctx, card["id"])
    assert services.preparation.ready(ctx) == []


def test_the_daily_limit_holds_and_nothing_is_prepared_for_a_paused_goal(
    services, ctx, clock, workspace, models
):
    paused = goal(services, ctx, workspace, "Paused goal")
    work(services, ctx, workspace, paused["id"], "Paused work")
    services.coaching.transition_goal(ctx, paused["id"], "paused", paused["revision"], "p1")
    assert services.preparation.tick(ctx) is None

    active = goal(services, ctx, workspace)
    for title in ("Streams", "Generics", "Records"):
        work(services, ctx, workspace, active["id"], title)
    assert services.preparation.tick(ctx) and services.preparation.tick(ctx)
    assert services.preparation.tick(ctx) is None  # two a day
    clock.advance(days=1)
    assert services.preparation.tick(ctx)["action_title"] == "Records"


def test_a_changed_goal_cancels_the_job_before_it_spends_anything(
    app, services, ctx, clock, workspace, models
):
    model = live(app, clock, ctx, models)  # any model call would fail the test: none scripted
    g = goal(services, ctx, workspace)
    work(services, ctx, workspace, g["id"], "Collections")
    services.misconceptions.create(ctx, workspace, "Expects HashMap to keep order", "", "m1")
    made = services.preparation.tick(ctx)
    assert made["kind"] == "exercise"
    services.coaching.transition_goal(ctx, g["id"], "paused", g["revision"], "p1")
    run_jobs(services)
    assert services.preparation.get(ctx, made["id"])["state"] == "cancelled"
    assert model.requests == []
    assert services.exercises.list(ctx, workspace) == []


def test_an_exercise_is_prepared_for_an_open_misconception(
    app, services, ctx, clock, workspace, models
):
    exercise = {
        "format": "apply", "prompt": "You print users in sign-up order. Which map?",
        "hint": "Think about iteration order.", "expected_answer": "LinkedHashMap.",
        "rubric": ["Names LinkedHashMap"], "source_id": "", "location_id": "",
    }  # fmt: skip
    live(app, clock, ctx, models, exercise)
    g = goal(services, ctx, workspace)
    work(services, ctx, workspace, g["id"], "Collections")
    item = services.misconceptions.create(ctx, workspace, "Expects HashMap to keep order", "", "m1")
    made = services.preparation.tick(ctx)
    run_jobs(services)
    (card,) = services.preparation.ready(ctx)
    assert card["id"] == made["id"] and card["target_label"] == item["statement"]
    ready = services.exercises.get(ctx, card["result"]["exercise_id"])
    assert ready["state"] == "ready" and ready["expected"] is None


def test_returning_after_a_break_shows_a_short_brief(app, services, ctx, clock, workspace, models):
    from test_focus import message

    thread = services.workspaces.create_thread(ctx, workspace, "Maps", "tutor", "t1")["id"]
    assert services.return_brief(ctx, workspace) is None  # never worked here
    mid = message(app, ctx, thread, workspace)
    services.focus.park(ctx, thread, mid, "Kafka exactly-once delivery", "p1")
    g = goal(services, ctx, workspace)
    work(services, ctx, workspace, g["id"], "Read about TreeMap")
    with app.state.db.write() as conn:
        conn.execute("UPDATE turns SET created_at = ?", (clock.now().isoformat(),))
    assert services.return_brief(ctx, workspace) is None  # not away long

    clock.advance(days=3)
    brief = services.return_brief(ctx, workspace)
    assert brief["away_days"] == 3
    assert brief["parked"][0]["text"] == "Kafka exactly-once delivery"
    assert [a["title"] for a in brief["upcoming"]] == ["Read about TreeMap"]
    assert brief["recall_due"] == 0 and brief["prepared"] == []
