from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.coaching.weekly import WeeklyCheckIns
from assistant.config import Settings
from assistant.core.contracts import DomainError

HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def coaching(db, clock):
    return CoachingService(db, clock)


@pytest.fixture
def checkins(db, clock):
    return WeeklyCheckIns(db, clock)


def todo_for(goal_id: str, title: str) -> ActionDraft:
    return ActionDraft(
        kind="commitment",
        goal_id=goal_id,
        title=title,
        reason="Chosen by the owner",
        minutes=15,
        finish_condition="Done",
        smaller_version=None,
        origin_message_id=None,
    )


def finish(coaching, owner, action, state, request_id):
    return coaching.transition(owner, action["id"], state, action["revision"], request_id)


def test_checkin_summarises_learning_and_personal_goals(coaching, checkins, owner, clock):
    learning = coaching.create_goal(owner, "workspace-a", "Java concurrency", False, "g1")
    personal = coaching.create_goal(owner, "workspace-a", "Walk daily", True, "g2")
    done = coaching.create(owner, "workspace-a", todo_for(learning["id"], "Locks"), "a1")
    finish(coaching, owner, done, "completed", "t1")
    walk = coaching.create(owner, "workspace-a", todo_for(personal["id"], "Walk"), "a2")
    finish(coaching, owner, walk, "dropped", "t2")
    clock.set(datetime(2026, 10, 25, 13, 0, tzinfo=UTC))  # Sunday evening IST

    checkin = checkins.create(owner, "c1")
    assert checkin["week_start"] == "2026-10-19"
    by_goal = {g["goal_id"]: g for g in checkin["summary"]["goals"]}
    assert by_goal[learning["id"]]["completed"] == ["Locks"]
    assert by_goal[learning["id"]]["personal"] is False
    assert by_goal[personal["id"]]["dropped"] == ["Walk"]
    assert by_goal[personal["id"]]["personal"] is True


def test_checkin_is_created_once_per_local_week(checkins, owner, clock):
    first = checkins.create(owner, "c1")
    again = checkins.create(owner, "c2")  # a new request ID in the same week
    assert again["id"] == first["id"]
    clock.set(datetime(2026, 10, 25, 18, 31, tzinfo=UTC))  # 00:01 IST Monday the 26th
    next_week = checkins.create(owner, "c3")
    assert next_week["id"] != first["id"]
    assert next_week["week_start"] == "2026-10-26"


def test_last_weeks_work_is_not_counted(coaching, checkins, owner, clock):
    goal = coaching.create_goal(owner, "workspace-a", "Java", False, "g1")
    action = coaching.create(owner, "workspace-a", todo_for(goal["id"], "Old"), "a1")
    finish(coaching, owner, action, "completed", "t1")
    clock.advance(days=7)
    checkin = checkins.create(owner, "c1")
    goals = {g["goal_id"]: g for g in checkin["summary"]["goals"]}
    assert goals[goal["id"]]["completed"] == []


def test_goal_changes_stay_suggestions_until_accepted(coaching, checkins, owner):
    goal = coaching.create_goal(owner, "workspace-a", "Walk daily", True, "g1")
    for n in range(2):
        action = coaching.create(owner, "workspace-a", todo_for(goal["id"], f"Walk {n}"), f"a{n}")
        finish(coaching, owner, action, "dropped", f"t{n}")
    checkin = checkins.create(owner, "c1")
    [proposal] = checkin["proposals"]
    assert proposal["goal_id"] == goal["id"]
    assert proposal["change"] == "paused"
    assert proposal["state"] == "suggested"
    assert coaching.get_goal(owner, goal["id"])["state"] == "active"

    accepted = checkins.accept_proposal(owner, checkin["id"], proposal["id"], "acc1")
    assert accepted["state"] == "accepted"
    assert coaching.get_goal(owner, goal["id"])["state"] == "paused"
    with pytest.raises(DomainError):
        checkins.decline_proposal(owner, checkin["id"], proposal["id"], "dec1")


def test_declined_proposal_leaves_the_goal(coaching, checkins, owner):
    goal = coaching.create_goal(owner, "workspace-a", "Walk daily", True, "g1")
    action = coaching.create(owner, "workspace-a", todo_for(goal["id"], "Walk"), "a1")
    finish(coaching, owner, action, "dropped", "t1")
    checkin = checkins.create(owner, "c1")
    [proposal] = checkin["proposals"]
    declined = checkins.decline_proposal(owner, checkin["id"], proposal["id"], "dec1")
    assert declined["state"] == "declined"
    assert coaching.get_goal(owner, goal["id"])["state"] == "active"


def test_other_owner_cannot_touch_my_checkin(checkins, owner, other_owner):
    checkin = checkins.create(owner, "c1")
    with pytest.raises(DomainError) as err:
        checkins.get(other_owner, checkin["id"])
    assert err.value.code == "not_found"


def test_weekly_checkin_route(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        first = client.post("/api/v1/weekly-checkins", json={"request_id": "c1"}, headers=HEADERS)
        assert first.status_code == 201
        again = client.post("/api/v1/weekly-checkins", json={"request_id": "c2"}, headers=HEADERS)
        assert again.json()["id"] == first.json()["id"]
        fetched = client.get(f"/api/v1/weekly-checkins/{first.json()['id']}")
        assert fetched.status_code == 200


async def test_a_live_model_words_the_week(db, clock, owner, coaching):
    from assistant.agent import jobs as agent_jobs
    from assistant.jobs.handlers import HANDLERS
    from assistant.jobs.service import JobService
    from assistant.jobs.worker import run_once
    from model_fakes import DONE, GatedModel, set_budget, text, usage

    jobs = JobService(db, clock)
    checkins = WeeklyCheckIns(db, clock, jobs)
    goal = coaching.create_goal(owner, "workspace-a", "Java concurrency", False, "g1")
    done = coaching.create(owner, "workspace-a", todo_for(goal["id"], "Locks"), "a1")
    finish(coaching, owner, done, "completed", "t1")
    clock.set(datetime(2026, 10, 25, 13, 0, tzinfo=UTC))
    made = checkins.create(owner, "c1")
    assert made["note"] is None

    set_budget(db, clock, owner)
    note = "Locks are done, which was the hard part of Java concurrency this week."
    model = GatedModel([text('{"note": "' + note + '"}'), usage(200, 40), DONE], paid=True)
    agent_jobs.configure({"conversation": model, "light": model})
    try:
        assert await run_once(jobs, HANDLERS, "w1")
    finally:
        agent_jobs.configure({})
    assert checkins.get(owner, made["id"])["note"] == note
    assert "Java concurrency" in model.requests[0].messages[0].plain_text()
    assert checkins.create(owner, "c2")["id"] == made["id"]  # still one per week
