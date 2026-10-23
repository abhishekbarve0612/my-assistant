"""The evening summary (V2 task A5): no model, once a day, nothing on a quiet day."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.companion.summary import EveningSummaries, tick_all
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.reminders.scheduler import ReminderScheduler

HEADERS = {"X-Assistant-Request": "1"}


def ist(hour: int, minute: int = 0, day: int = 22) -> datetime:
    """A moment on the owner's clock (Asia/Kolkata is UTC+05:30), as UTC."""
    total = hour * 60 + minute - 330
    return datetime(2026, 10, day, total // 60, total % 60, tzinfo=UTC)


class RecordingPush:
    def __init__(self) -> None:
        self.messages: list[tuple[str, dict]] = []

    def send(self, owner_id: str, message: dict) -> dict:
        self.messages.append((owner_id, message))
        return {"sent": 1, "removed": 0, "failed": 0}


@pytest.fixture
def coaching(db, clock):
    return CoachingService(db, clock)


@pytest.fixture
def push():
    return RecordingPush()


@pytest.fixture
def summaries(db, clock, push):
    return EveningSummaries(db, clock, push)


def todo(coaching, owner, title: str, workspace="workspace-a") -> dict:
    return coaching.create(
        owner,
        workspace,
        ActionDraft(
            kind="todo",
            goal_id=None,
            title=title,
            reason="",
            minutes=15,
            finish_condition="",
            smaller_version=None,
            origin_message_id=None,
        ),
        f"make-{title}",
    )


def move(coaching, owner, action: dict, state: str, **extra) -> dict:
    return coaching.transition(
        owner, action["id"], state, action["revision"], f"{state}-{action['id']}", **extra
    )


def at(clock, when: datetime) -> datetime:
    clock.set(when)
    return clock.now()


def test_nothing_before_the_time_and_nothing_on_a_quiet_day(summaries, owner, clock, push):
    todo(CoachingService(summaries.db, clock), owner, "Open but untouched")
    assert summaries.tick(owner, at(clock, ist(19))) == []
    assert summaries.get(owner)["workspaces"] == []
    assert push.messages == []


def test_done_moved_and_tomorrows_first_step(summaries, coaching, owner, clock, push):
    at(clock, ist(9))
    finished = todo(coaching, owner, "Read chapter 3")
    later = todo(coaching, owner, "Solve two DSA problems")
    waiting = todo(coaching, owner, "Revise HashMap internals")
    move(coaching, owner, finished, "completed")
    move(coaching, owner, later, "deferred", deferred_until="2026-10-23")

    assert summaries.tick(owner, at(clock, ist(17, 59))) == []
    written = summaries.tick(owner, at(clock, ist(18)))
    assert len(written) == 1
    day = summaries.get(owner)
    assert day["local_date"] == "2026-10-22" and day["dismissed"] is False
    [workspace] = day["workspaces"]
    assert [a["title"] for a in workspace["done"]] == ["Read chapter 3"]
    assert [a["title"] for a in workspace["moved"]] == ["Solve two DSA problems"]
    assert workspace["next"]["title"] == "Solve two DSA problems"  # moved to tomorrow first
    assert waiting["id"] not in [a["id"] for a in workspace["done"] + workspace["moved"]]

    [(owner_id, message)] = push.messages
    assert owner_id == owner.owner_id
    assert message["body"] == "1 done, 1 moved. Tomorrow's first step is ready."
    assert "chapter" not in message["body"]  # counts only on the lock screen
    # No streaks and no debt: only these fields, and a plain message.
    assert set(workspace) == {"workspace_id", "workspace_title", "done", "moved", "next"}
    for word in ("streak", "behind", "owe", "missed"):
        assert word not in message["body"].lower()

    # Once a day: later ticks write and send nothing more.
    move(coaching, owner, waiting, "completed")
    assert summaries.tick(owner, at(clock, ist(21))) == []
    assert len(push.messages) == 1


def test_the_time_is_a_setting_from_17_00(db, clock, owner, coaching, summaries, push):
    scheduler = ReminderScheduler(db, clock)
    assert scheduler.settings(owner)["evening_summary_time"] == "18:00"
    with pytest.raises(DomainError):
        scheduler.update_settings(owner, {"evening_summary_time": "16:30"}, "early")
    scheduler.update_settings(owner, {"evening_summary_time": "20:15"}, "late")
    at(clock, ist(9))
    move(coaching, owner, todo(coaching, owner, "One thing"), "completed")
    assert summaries.tick(owner, at(clock, ist(20, 14))) == []
    assert len(summaries.tick(owner, at(clock, ist(20, 15)))) == 1
    scheduler.update_settings(owner, {"evening_summary_time": None}, "off")
    at(clock, ist(9, day=23))
    move(coaching, owner, todo(coaching, owner, "Another"), "completed")
    assert summaries.tick(owner, at(clock, ist(23, day=23))) == []


def test_quiet_hours_keep_the_summary_in_the_app(db, clock, owner, coaching, summaries, push):
    ReminderScheduler(db, clock).update_settings(
        owner, {"evening_summary_time": "22:30", "quiet_start": "22:00"}, "s"
    )
    at(clock, ist(9))
    move(coaching, owner, todo(coaching, owner, "Late day"), "completed")
    assert len(summaries.tick(owner, at(clock, ist(22, 30)))) == 1
    assert push.messages == []
    assert summaries.get(owner)["workspaces"]


def test_summaries_are_per_owner_and_a_deleted_action_drops_out(
    db, clock, owner, other_owner, coaching, summaries
):
    at(clock, ist(9))
    gone = todo(coaching, owner, "Will be deleted")
    move(coaching, owner, gone, "completed")
    tick_all(summaries, at(clock, ist(18, 5)))
    assert summaries.get(other_owner)["workspaces"] == []
    with db.write() as conn:
        conn.execute("DELETE FROM actions WHERE id = ?", (gone["id"],))
    assert summaries.get(owner)["workspaces"] == []


def test_routes_show_and_dismiss_the_summary(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w"}, headers=HEADERS
        ).json()
        services = app.state.services
        ctx = services.identity.local_context()
        at(clock, ist(9))
        coaching = CoachingService(app.state.db, clock)
        action = todo(coaching, ctx, "Spring Boot basics", workspace["id"])
        move(coaching, ctx, action, "completed")
        services.evening_summaries.push = None
        services.evening_summaries.tick(ctx, at(clock, ist(18)))
        day = client.get("/api/v1/companion/evening-summary").json()
        assert day["workspaces"][0]["workspace_title"] == "Java"
        assert (
            client.get(
                "/api/v1/companion/evening-summary", params={"local_date": "22-10-2026"}
            ).status_code
            == 422
        )
        dismissed = client.post(
            "/api/v1/companion/evening-summary/dismiss",
            json={"local_date": "2026-10-22", "request_id": "d1"},
            headers=HEADERS,
        )
        assert dismissed.json()["dismissed"] is True
        assert client.get("/api/v1/companion/evening-summary").json()["dismissed"] is True


async def test_a_live_model_adds_a_note_in_its_own_words(db, clock, owner, coaching):
    from assistant.agent import jobs as agent_jobs
    from assistant.jobs.handlers import HANDLERS
    from assistant.jobs.service import JobService
    from assistant.jobs.worker import run_once
    from model_fakes import DONE, GatedModel, set_budget, text, usage

    jobs = JobService(db, clock)
    summaries = EveningSummaries(db, clock, None, jobs)
    at(clock, ist(9))
    move(coaching, owner, todo(coaching, owner, "Read chapter 3"), "completed")
    summaries.tick(owner, at(clock, ist(18)))
    assert summaries.get(owner)["note"] is None  # the record stands on its own

    set_budget(db, clock, owner)
    note = "You got through chapter 3 today. Tomorrow can start wherever feels easiest."
    model = GatedModel([text('{"note": "' + note + '"}'), usage(200, 40), DONE], paid=True)
    agent_jobs.configure({"conversation": model, "light": model})
    try:
        assert await run_once(jobs, HANDLERS, "w1")
    finally:
        agent_jobs.configure({})
    assert summaries.get(owner)["note"] == note
    sent = model.requests[0].messages[0].plain_text()
    assert "Read chapter 3" in sent


async def test_without_a_live_model_the_record_stays_the_summary(db, clock, owner, coaching):
    from assistant.jobs.handlers import HANDLERS
    from assistant.jobs.service import JobService
    from assistant.jobs.worker import run_once

    jobs = JobService(db, clock)
    summaries = EveningSummaries(db, clock, None, jobs)
    at(clock, ist(9))
    move(coaching, owner, todo(coaching, owner, "Read chapter 3"), "completed")
    summaries.tick(owner, at(clock, ist(18)))
    assert await run_once(jobs, HANDLERS, "w1")
    day = summaries.get(owner)
    assert day["note"] is None and day["workspaces"][0]["done"][0]["title"] == "Read chapter 3"
