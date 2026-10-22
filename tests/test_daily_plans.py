from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.daily import DailyPlanner
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.config import Settings
from assistant.core.contracts import DomainError

HEADERS = {"X-Assistant-Request": "1"}
TODAY = "2026-10-22"  # the clock fixture is 10:00 IST on a Thursday


class FakeAvailability:
    def __init__(self, minutes_by_weekday: dict[int, int]) -> None:
        self.minutes_by_weekday = minutes_by_weekday

    def minutes_for(self, ctx, weekday: int) -> int | None:
        return self.minutes_by_weekday.get(weekday)


class FakeRecall:
    def __init__(self, items: list[dict]) -> None:
        self.items = items

    def due_on(self, ctx, workspace_id: str, local_date: str) -> list[dict]:
        return self.items


@pytest.fixture
def coaching(db, clock):
    return CoachingService(db, clock)


@pytest.fixture
def goal(coaching, owner):
    return coaching.create_goal(owner, "workspace-a", "Learn Java concurrency", False, "g1")


def make_planner(db, clock, availability=None, recall=None):
    return DailyPlanner(db, clock, availability=availability, recall=recall)


def draft(goal_id, title, minutes, **overrides) -> ActionDraft:
    fields = {
        "kind": "suggestion",
        "goal_id": goal_id,
        "title": title,
        "reason": "Follows from yesterday's session",
        "minutes": minutes,
        "finish_condition": "Done when the exercise passes",
        "smaller_version": None,
        "origin_message_id": None,
    }
    return ActionDraft(**{**fields, **overrides})


def minutes_of(coaching, owner, plan) -> int:
    actions = {a["id"]: a for a in coaching.list_actions(owner, "workspace-a")}
    total = sum(actions[i]["minutes"] for i in plan.action_ids)
    return total + sum(item["minutes"] for item in plan.items if item["slot"] == "review")


def test_plan_fits_declared_minutes_and_three_items(db, clock, coaching, owner, goal):
    planner = make_planner(db, clock)
    drafts = [draft(goal["id"], f"Task {n}", m) for n, m in enumerate([20, 15, 10, 5, 5])]
    plan = planner.save(owner, "workspace-a", TODAY, 30, drafts, None, "p1")
    assert plan.local_date == TODAY
    assert plan.available_minutes == 30
    assert minutes_of(coaching, owner, plan) <= 30
    assert 1 <= len(plan.items) <= 3
    assert plan.items[0]["slot"] == "primary"
    assert plan.items[0]["optional"] is False
    assert all(item["optional"] for item in plan.items[1:])  # stretch items are optional
    states = {a["state"] for a in coaching.list_actions(owner, "workspace-a")}
    assert states == {"suggested"}


def test_repeated_request_makes_no_duplicate_actions(db, clock, coaching, owner, goal):
    planner = make_planner(db, clock)
    drafts = [draft(goal["id"], "Task", 20)]
    first = planner.save(owner, "workspace-a", TODAY, 30, drafts, None, "p1")
    again = planner.save(owner, "workspace-a", TODAY, 30, drafts, None, "p1")
    assert first == again
    assert len(coaching.list_actions(owner, "workspace-a")) == 1


def test_stale_plan_revision_is_refused(db, clock, owner, goal):
    planner = make_planner(db, clock)
    first = planner.save(owner, "workspace-a", TODAY, 30, [], None, "p1")
    second = planner.save(owner, "workspace-a", TODAY, 45, [], first.revision, "p2")
    assert second.revision != first.revision
    with pytest.raises(DomainError) as err:
        planner.save(owner, "workspace-a", TODAY, 20, [], first.revision, "p3")
    assert err.value.code == "stale_revision"
    with pytest.raises(DomainError) as err:
        planner.save(owner, "workspace-a", TODAY, 20, [], None, "p4")
    assert err.value.code == "stale_revision"
    assert len(planner.revisions(owner, "workspace-a", TODAY)) == 2


def test_accepted_commitments_are_not_silently_replaced(db, clock, coaching, owner, goal):
    planner = make_planner(db, clock)
    first = planner.save(
        owner, "workspace-a", TODAY, 30, [draft(goal["id"], "Keep me", 15)], None, "p1"
    )
    kept = coaching.get_action(owner, first.action_ids[0])
    coaching.transition(owner, kept["id"], "accepted", kept["revision"], "t1")
    second = planner.save(
        owner,
        "workspace-a",
        TODAY,
        30,
        [draft(goal["id"], "New one", 10), draft(goal["id"], "Too big", 20)],
        first.revision,
        "p2",
    )
    assert second.action_ids[0] == kept["id"]
    titles = [coaching.get_action(owner, i)["title"] for i in second.action_ids]
    assert titles == ["Keep me", "New one"]
    assert minutes_of(coaching, owner, second) <= 30


def test_shrunk_commitment_frees_its_minutes_on_replan(db, clock, coaching, owner, goal):
    big = draft(goal["id"], "Whole chapter", 30, smaller_version="One section")
    planner = make_planner(db, clock)
    first = planner.save(owner, "workspace-a", TODAY, 30, [big], None, "p1")
    action = coaching.get_action(owner, first.action_ids[0])
    action = coaching.transition(owner, action["id"], "accepted", action["revision"], "t1")
    coaching.shrink(owner, action["id"], action["revision"], "s1")
    second = planner.save(
        owner, "workspace-a", TODAY, 30, [draft(goal["id"], "Extra", 15)], first.revision, "p2"
    )
    assert second.items[0]["minutes"] == 15  # the stored item follows the shrink
    titles = [coaching.get_action(owner, i)["title"] for i in second.action_ids]
    assert titles == ["One section", "Extra"]


def test_unplanned_accepted_commitments_come_first(db, clock, coaching, owner, goal):
    existing = coaching.create(owner, "workspace-a", draft(goal["id"], "Mine", 10), "c1")
    assert existing["state"] == "accepted"
    plan = make_planner(db, clock).save(
        owner, "workspace-a", TODAY, 30, [draft(goal["id"], "New", 25)], None, "p1"
    )
    assert plan.action_ids == [existing["id"]]  # the new 25-minute item no longer fits


def test_available_minutes_default_from_weekly_availability(db, clock, owner, goal):
    planner = make_planner(db, clock, availability=FakeAvailability({3: 40}))  # Thursday
    plan = planner.save(owner, "workspace-a", TODAY, None, [], None, "p1")
    assert plan.available_minutes == 40
    with pytest.raises(DomainError) as err:
        make_planner(db, clock).save(owner, "workspace-a", "2026-10-23", None, [], None, "p2")
    assert err.value.code == "invalid"


def test_zero_minute_day_accepts_no_new_work(db, clock, coaching, owner, goal):
    planner = make_planner(db, clock, recall=FakeRecall([{"id": "r1", "question": "Q?"}]))
    plan = planner.save(owner, "workspace-a", TODAY, 0, [draft(goal["id"], "x", 5)], None, "p1")
    assert plan.items == []
    assert coaching.list_actions(owner, "workspace-a") == []


def test_review_slot_comes_from_due_recall_items(db, clock, owner, goal):
    recall = FakeRecall([{"id": f"r{n}", "question": f"Q{n}?"} for n in range(7)])
    planner = make_planner(db, clock, recall=recall)
    plan = planner.save(
        owner, "workspace-a", TODAY, 30, [draft(goal["id"], "Main", 20)], None, "p1"
    )
    slots = [item["slot"] for item in plan.items]
    assert slots == ["primary", "review"]
    review = plan.items[1]
    assert review["recall_ids"] == ["r0", "r1", "r2", "r3", "r4"]
    assert review["minutes"] == 10
    assert review["action_id"] is None


def test_review_slot_shrinks_to_what_fits(db, clock, owner, goal):
    recall = FakeRecall([{"id": f"r{n}", "question": "?"} for n in range(5)])
    plan = make_planner(db, clock, recall=recall).save(
        owner, "workspace-a", TODAY, 25, [draft(goal["id"], "Main", 20)], None, "p1"
    )
    assert plan.items[1]["recall_ids"] == ["r0", "r1"]


def test_opening_today_twice_makes_one_plan(db, clock, owner, goal):
    planner = make_planner(db, clock, availability=FakeAvailability({3: 30}))
    first = planner.open_today(owner, "workspace-a")
    again = planner.open_today(owner, "workspace-a")
    assert first == again
    assert len(planner.revisions(owner, "workspace-a", TODAY)) == 1


def test_local_date_turns_at_ist_midnight(db, clock, owner, goal):
    planner = make_planner(db, clock, availability=FakeAvailability({3: 30, 4: 30}))
    clock.set(datetime(2026, 10, 22, 18, 29, tzinfo=UTC))  # 23:59 IST
    assert planner.open_today(owner, "workspace-a").local_date == "2026-10-22"
    clock.advance(minutes=2)  # 00:01 IST on the 23rd
    assert planner.open_today(owner, "workspace-a").local_date == "2026-10-23"


def test_missed_work_waits_for_a_decision(db, clock, coaching, owner, goal):
    planner = make_planner(db, clock, availability=FakeAvailability({3: 30, 4: 30}))
    first = planner.save(
        owner, "workspace-a", TODAY, 30, [draft(goal["id"], "Yesterday", 20)], None, "p1"
    )
    action = coaching.get_action(owner, first.action_ids[0])
    coaching.transition(owner, action["id"], "accepted", action["revision"], "t1")
    clock.advance(days=1)
    tomorrow = planner.open_today(owner, "workspace-a")
    assert tomorrow.action_ids == []  # no automatic carryover
    assert tomorrow.missed == [action["id"]]


def test_deferred_work_returns_on_its_date(db, clock, coaching, owner, goal):
    action = coaching.create(owner, "workspace-a", draft(goal["id"], "Later", 10), "c1")
    coaching.transition(
        owner, action["id"], "deferred", action["revision"], "t1", deferred_until="2026-10-23"
    )
    planner = make_planner(db, clock, availability=FakeAvailability({3: 30, 4: 30}))
    assert planner.open_today(owner, "workspace-a").action_ids == []
    clock.advance(days=1)
    assert planner.open_today(owner, "workspace-a").action_ids == [action["id"]]


def test_other_owner_cannot_plan_in_my_workspace(db, clock, other_owner, owner):
    with pytest.raises(DomainError) as err:
        make_planner(db, clock).save(other_owner, "workspace-a", TODAY, 30, [], None, "p1")
    assert err.value.code == "not_found"


def test_daily_plan_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        ).json()
        base = f"/api/v1/workspaces/{workspace['id']}/daily-plans"
        made = client.post(
            base,
            json={"local_date": TODAY, "available_minutes": 30, "request_id": "p1"},
            headers=HEADERS,
        )
        assert made.status_code == 201
        assert made.json()["available_minutes"] == 30
        fetched = client.get(f"{base}/{TODAY}")
        assert fetched.status_code == 200
        assert fetched.json()["revision"] == made.json()["revision"]
        assert client.get(f"{base}/2026-01-01").status_code == 404
        no_minutes = client.post(
            base, json={"local_date": "2026-10-23", "request_id": "p2"}, headers=HEADERS
        )
        assert no_minutes.status_code == 422


def test_opening_today_adds_work_accepted_later(db, clock, coaching, owner, goal):
    planner = make_planner(db, clock, availability=FakeAvailability({3: 30}))
    first = planner.open_today(owner, "workspace-a")
    assert first.action_ids == []
    later = coaching.create(owner, "workspace-a", draft(goal["id"], "Accepted later", 20), "c1")
    second = planner.open_today(owner, "workspace-a")
    assert second.action_ids == [later["id"]]
    too_big = coaching.create(owner, "workspace-a", draft(goal["id"], "Too big", 20), "c2")
    assert too_big["state"] == "accepted"
    third = planner.open_today(owner, "workspace-a")
    assert third == second  # nothing fits, so no new revision
    assert len(planner.revisions(owner, "workspace-a", TODAY)) == 2
