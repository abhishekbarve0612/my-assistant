from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.daily import DailyPlanner
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.reminders.scheduler import ReminderScheduler

HEADERS = {"X-Assistant-Request": "1"}
IST = ZoneInfo("Asia/Kolkata")


def ist(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=IST)


class SpyChannel:
    name = "spy"

    def __init__(self) -> None:
        self.delivered: list[str] = []
        self.withdrawn: list[str] = []

    def deliver(self, reminder) -> dict:
        self.delivered.append(reminder.id)
        return {"spy": True}

    def withdraw(self, reminder) -> None:
        self.withdrawn.append(reminder.id)


class FakeRoutine:
    def __init__(self, occurrences: list[dict]) -> None:
        self.list = occurrences

    def occurrences(self, ctx, local_date: str) -> list[dict]:
        return [o for o in self.list if o["at"].astimezone(IST).date().isoformat() == local_date]


@pytest.fixture
def coaching(db, clock):
    return CoachingService(db, clock)


@pytest.fixture
def spy():
    return SpyChannel()


@pytest.fixture
def scheduler(db, clock, spy):
    return ReminderScheduler(db, clock, channels=[spy])


def todo(coaching, owner, title, due, request_id):
    return coaching.create(
        owner,
        "workspace-a",
        ActionDraft(
            kind="todo",
            goal_id=None,
            title=title,
            reason="",
            minutes=10,
            finish_condition="",
            smaller_version=None,
            origin_message_id=None,
            due_at=due,
        ),
        request_id,
    )


def acts(reminders):
    """Only reminders for actions; the weekly check-in reminder is on by default."""
    return [r for r in reminders if r.target_kind == "action"]


def at(clock, when: datetime) -> datetime:
    clock.set(when)
    return clock.now()


def test_a_due_todo_makes_one_reminder(scheduler, coaching, owner, clock):
    item = todo(coaching, owner, "Pay the bill", ist(22, 12), "t1")
    first = scheduler.plan(owner, clock.now())
    again = scheduler.plan(owner, clock.now())
    mine = [r for r in again if r.target_id == item["id"]]
    assert len(mine) == 1
    assert [r.id for r in first] == [r.id for r in again]
    assert mine[0].due_at == ist(22, 12)
    assert mine[0].state == "scheduled"


def test_suggestions_make_no_reminders(scheduler, coaching, owner, clock):
    goal = coaching.create_goal(owner, "workspace-a", "Java", False, "g1")
    DailyPlanner(db=coaching.db, clock=clock).save(
        owner,
        "workspace-a",
        "2026-10-22",
        30,
        [
            ActionDraft(
                kind="suggestion",
                goal_id=goal["id"],
                title="Idea",
                reason="r",
                minutes=10,
                finish_condition="f",
                smaller_version=None,
                origin_message_id=None,
            )
        ],
        None,
        "p1",
    )
    assert acts(scheduler.plan(owner, clock.now())) == []


def test_accepted_commission_is_reminded_on_its_day(scheduler, coaching, owner, clock):
    goal = coaching.create_goal(owner, "workspace-a", "Java", False, "g1")
    plan = DailyPlanner(db=coaching.db, clock=clock).save(
        owner,
        "workspace-a",
        "2026-10-22",
        30,
        [
            ActionDraft(
                kind="commitment",
                goal_id=goal["id"],
                title="Write the lock demo",
                reason="r",
                minutes=20,
                finish_condition="f",
                smaller_version=None,
                origin_message_id=None,
            )
        ],
        None,
        "p1",
    )
    action = coaching.get_action(owner, plan.action_ids[0])
    assert acts(scheduler.plan(owner, clock.now())) == []  # still only a suggestion
    coaching.transition(owner, action["id"], "accepted", action["revision"], "a1")
    [reminder] = acts(scheduler.plan(owner, clock.now()))
    assert reminder.target_id == action["id"]
    assert reminder.due_at == ist(22, 18)  # the default commission time


def test_quiet_hours_defer_delivery(scheduler, coaching, owner, clock):
    todo(coaching, owner, "Late thing", ist(22, 23), "t1")
    [reminder] = acts(scheduler.plan(owner, clock.now()))
    assert reminder.due_at == ist(23, 8)
    assert reminder.original_due_at == ist(22, 23)
    assert scheduler.tick(owner, at(clock, ist(22, 23)))["delivered"] == []
    assert scheduler.tick(owner, at(clock, ist(23, 8)))["delivered"] == [reminder.id]


def test_a_fourth_action_reminder_in_a_day_is_held(scheduler, coaching, owner, clock, spy):
    times = [ist(22, 11), ist(22, 12), ist(22, 13), ist(22, 14)]
    for n, when in enumerate(times):
        todo(coaching, owner, f"Task {n}", when, f"t{n}")
    scheduler.plan(owner, clock.now())
    delivered = []
    for when in times:
        delivered += scheduler.tick(owner, at(clock, when))["delivered"]
    assert len(delivered) == 3
    assert len(spy.delivered) == 3
    states = sorted(r.state for r in acts(scheduler.list(owner)))
    assert states == ["delivered", "delivered", "delivered", "held"]


def test_routine_nudges_have_their_own_limits(db, clock, coaching, owner, spy):
    routine = FakeRoutine(
        [
            {"id": "eye", "kind": "eye_break", "at": ist(22, 11, 20), "title": "Eye break"},
            {"id": "late", "kind": "custom", "at": ist(22, 23, 30), "title": "Too late"},
        ]
    )
    scheduler = ReminderScheduler(db, clock, channels=[spy], routine=routine)
    for n, when in enumerate([ist(22, 11), ist(22, 11, 5), ist(22, 11, 10)]):
        todo(coaching, owner, f"Task {n}", when, f"t{n}")
    planned = scheduler.plan(owner, clock.now())
    assert [r.title for r in planned if r.target_kind == "routine"] == ["Eye break"]
    for when in [ist(22, 11), ist(22, 11, 5), ist(22, 11, 10), ist(22, 11, 20)]:
        scheduler.tick(owner, at(clock, when))
    assert len(spy.delivered) == 4  # three actions plus the eye break, which is not capped


def test_snooze_and_skip(scheduler, coaching, owner, clock):
    todo(coaching, owner, "Call back", ist(22, 11), "t1")
    todo(coaching, owner, "Water plants", ist(22, 12), "t2")
    scheduler.plan(owner, clock.now())
    [first] = scheduler.tick(owner, at(clock, ist(22, 11)))["delivered"]
    snoozed = scheduler.snooze(owner, first, 15, "s1")
    assert snoozed.state == "snoozed"
    assert snoozed.due_at == ist(22, 11, 15)
    assert scheduler.tick(owner, at(clock, ist(22, 11, 10)))["delivered"] == []
    assert scheduler.tick(owner, at(clock, ist(22, 11, 15)))["delivered"] == [first]
    second = next(r for r in scheduler.list(owner) if r.title == "Water plants")
    skipped = scheduler.skip(owner, second.id, "k1")
    assert skipped.state == "skipped"
    assert scheduler.tick(owner, at(clock, ist(22, 12)))["delivered"] == []
    assert scheduler.snooze(owner, first, 15, "s1").id == first  # same request, same result
    with pytest.raises(DomainError):
        scheduler.snooze(owner, second.id, 15, "s2")  # a skipped reminder stays skipped


def test_missed_reminders_become_one_catch_up_card(scheduler, coaching, owner, clock, spy):
    for n, hour in enumerate([11, 12, 13]):
        todo(coaching, owner, f"Task {n}", ist(22, hour), f"t{n}")
    scheduler.plan(owner, clock.now())
    # The Mac slept from 10:00 to 15:00: no tick ran.
    result = scheduler.tick(owner, at(clock, ist(22, 15)))
    assert result["delivered"] == []
    assert spy.delivered == []
    card = result["catch_up"]
    assert len(card["items"]) == 3
    assert {o for item in card["items"] for o in item["options"]} == {"shrink", "defer", "drop"}
    again = scheduler.tick(owner, at(clock, ist(22, 16)))
    assert again["catch_up"]["id"] == card["id"]
    assert scheduler.catch_up(owner, clock.now())["id"] == card["id"]


def test_a_missed_reminder_never_nags(scheduler, coaching, owner, clock, spy):
    todo(coaching, owner, "Task", ist(22, 11), "t1")
    scheduler.plan(owner, clock.now())
    card = scheduler.tick(owner, at(clock, ist(22, 15)))["catch_up"]
    scheduler.dismiss_catch_up(owner, card["id"], "d1")
    for hour in (16, 17, 18, 19):
        assert scheduler.tick(owner, at(clock, ist(22, hour)))["delivered"] == []
    assert scheduler.catch_up(owner, clock.now()) is None
    assert [r.state for r in acts(scheduler.list(owner))] == ["missed"]
    assert spy.delivered == []


def test_catch_up_items_drop_off_after_two_days(scheduler, coaching, owner, clock, spy):
    todo(coaching, owner, "Task", ist(22, 11), "t1")
    scheduler.plan(owner, clock.now())
    card = scheduler.tick(owner, at(clock, ist(22, 15)))["catch_up"]
    assert card["items"][0]["added_at"]
    assert scheduler.catch_up(owner, ist(24, 14))["id"] == card["id"]
    # Two days after it first showed, the item and its card are gone; nothing is carried over.
    assert scheduler.catch_up(owner, ist(24, 16)) is None
    assert scheduler.catch_up(owner, ist(25, 9)) is None


def test_dismissing_one_catch_up_item_sticks(scheduler, coaching, owner, clock, spy):
    todo(coaching, owner, "First", ist(22, 11), "t1")
    todo(coaching, owner, "Second", ist(22, 12), "t2")
    scheduler.plan(owner, clock.now())
    card = scheduler.tick(owner, at(clock, ist(22, 15)))["catch_up"]
    first, second = (item["reminder_id"] for item in card["items"])
    scheduler.dismiss_catch_up_item(owner, card["id"], first, "d1")
    scheduler.dismiss_catch_up_item(owner, card["id"], first, "d1")  # same request, same result
    assert [i["reminder_id"] for i in scheduler.catch_up(owner, clock.now())["items"]] == [second]
    with pytest.raises(DomainError):
        scheduler.dismiss_catch_up_item(owner, card["id"], first, "d2")
    scheduler.dismiss_catch_up_item(owner, card["id"], second, "d3")
    assert scheduler.catch_up(owner, clock.now()) is None


def test_finished_todo_withdraws_its_reminder(scheduler, coaching, owner, clock, spy):
    item = todo(coaching, owner, "Task", ist(22, 11), "t1")
    scheduler.plan(owner, clock.now())
    coaching.transition(owner, item["id"], "completed", item["revision"], "c1")
    assert acts(scheduler.plan(owner, clock.now())) == []
    assert [r.state for r in acts(scheduler.list(owner))] == ["withdrawn"]
    assert scheduler.tick(owner, at(clock, ist(22, 11)))["delivered"] == []


def test_moved_todo_moves_its_reminder(scheduler, coaching, owner, clock):
    item = todo(coaching, owner, "Task", ist(22, 11), "t1")
    [before] = acts(scheduler.plan(owner, clock.now()))
    coaching.reschedule(owner, item["id"], ist(22, 17), item["revision"], "m1")
    [after] = acts(scheduler.plan(owner, clock.now()))
    assert after.id == before.id
    assert after.due_at == ist(22, 17)


def test_weekly_checkin_and_optional_morning_prompt(db, clock, owner, spy):
    mornings = []
    scheduler = ReminderScheduler(
        db, clock, channels=[spy], on_morning=lambda ctx: mornings.append(ctx.owner_id)
    )
    kinds = {r.target_kind for r in scheduler.plan(owner, clock.now())}
    assert kinds == {"weekly_checkin"}  # the morning prompt is opt-in
    [checkin] = [r for r in scheduler.list(owner) if r.target_kind == "weekly_checkin"]
    assert checkin.due_at == ist(25, 19)  # Sunday evening
    assert checkin.on_calendar  # reaches the phone even while the Mac sleeps
    scheduler.update_settings(owner, {"morning_prompt": "08:30"}, "set1")
    scheduler.plan(owner, clock.now())
    scheduler.tick(owner, at(clock, ist(23, 8, 30)))
    assert mornings == ["owner-a"]


def test_settings_validation(scheduler, owner):
    settings = scheduler.settings(owner)
    assert settings["quiet_start"] == "22:00"
    assert settings["quiet_end"] == "08:00"
    assert settings["max_action_reminders"] == 3
    assert settings["morning_prompt"] is None
    for bad in ({"quiet_start": "25:00"}, {"max_action_reminders": 9}, {"color": "red"}):
        with pytest.raises(DomainError) as err:
            scheduler.update_settings(owner, bad, f"bad-{len(str(bad))}")
        assert err.value.code == "invalid"


def test_other_owner_cannot_touch_my_reminders(scheduler, coaching, owner, other_owner, clock):
    todo(coaching, owner, "Task", ist(22, 11), "t1")
    [reminder] = acts(scheduler.plan(owner, clock.now()))
    with pytest.raises(DomainError) as err:
        scheduler.skip(other_owner, reminder.id, "x1")
    assert err.value.code == "not_found"
    assert scheduler.list(other_owner) == []


def test_reminder_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        settings = client.get("/api/v1/reminders/settings")
        assert settings.status_code == 200
        changed = client.patch(
            "/api/v1/reminders/settings",
            json={"quiet_start": "23:00", "request_id": "s1"},
            headers=HEADERS,
        )
        assert changed.status_code == 200
        assert changed.json()["quiet_start"] == "23:00"
        bad = client.patch(
            "/api/v1/reminders/settings",
            json={"quiet_end": "noon", "request_id": "s2"},
            headers=HEADERS,
        )
        assert bad.status_code == 422
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Life", "request_id": "w1"}, headers=HEADERS
        ).json()
        due = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
        client.post(
            f"/api/v1/workspaces/{workspace['id']}/actions",
            json={"kind": "todo", "title": "Renew passport", "due_at": due, "request_id": "a1"},
            headers=HEADERS,
        )
        planned = client.post("/api/v1/reminders", json={"request_id": "p1"}, headers=HEADERS)
        assert planned.status_code == 200
        items = client.get("/api/v1/reminders").json()["items"]
        todo_reminder = next(r for r in items if r["target_kind"] == "action")
        skipped = client.post(
            f"/api/v1/reminders/{todo_reminder['id']}/skip",
            json={"request_id": "k1"},
            headers=HEADERS,
        )
        assert skipped.json()["state"] == "skipped"
        assert client.get("/api/v1/reminders/catch-up").json() == {"card": None}


def test_mentor_nudges_feed_routine_reminders(db, clock, owner, spy):
    from assistant.reminders.scheduler import MentorRoutine

    class FakeMentor:
        def __init__(self) -> None:
            self.quiet = None

        def nudges(self, ctx, local_date, quiet_hours):
            self.quiet = quiet_hours
            if local_date != "2026-10-22":
                return []
            at = ist(22, 13).astimezone(UTC).isoformat()
            return [
                {
                    "routine_item_id": "lunch",
                    "kind": "lunch",
                    "title": "Lunch",
                    "local_time": "13:00",
                    "at": at,
                }
            ]

    mentor = FakeMentor()
    scheduler = ReminderScheduler(db, clock, channels=[spy], routine=MentorRoutine(db, mentor))
    scheduler.update_settings(owner, {"quiet_start": "23:00"}, "q1")
    [lunch] = [r for r in scheduler.plan(owner, clock.now()) if r.target_kind == "routine"]
    assert lunch.title == "Lunch"
    assert lunch.due_at == ist(22, 13)
    assert mentor.quiet[0].hour == 23
