import json
from datetime import datetime
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from googleapiclient.discovery import build
from googleapiclient.http import HttpMockSequence

from assistant.app import create_app
from assistant.calendar.google import SCOPES, GoogleCalendar, event_id_for
from assistant.calendar.port import CalendarSync, FakeCalendar
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.config import Settings
from assistant.reminders.scheduler import ReminderScheduler

HEADERS = {"X-Assistant-Request": "1"}
IST = ZoneInfo("Asia/Kolkata")


def ist(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=IST)


@pytest.fixture
def coaching(db, clock):
    return CoachingService(db, clock)


@pytest.fixture
def fake():
    return FakeCalendar()


@pytest.fixture
def sync(db, clock, fake):
    calendar = CalendarSync(db, clock, port_factory=lambda ctx: fake)
    return calendar


@pytest.fixture
def scheduler(db, clock, sync):
    return ReminderScheduler(db, clock, channels=[], calendar=sync)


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


def all_events(fake):
    [calendar_id] = [cid for cid, name in fake.calendars.items() if name == "Assistant"]
    return fake.events.get(calendar_id, {})


def assistant_events(fake):
    """Events other than the weekly check-in, which is always there once it is set."""
    return {k: e for k, e in all_events(fake).items() if e["title"] != "Weekly check-in"}


def test_the_weekly_check_in_is_on_the_calendar(scheduler, sync, owner, clock, fake):
    sync.connect(owner, "Assistant", "c1")
    scheduler.tick(owner, clock.now())
    [checkin] = [e for e in all_events(fake).values() if e["title"] == "Weekly check-in"]
    assert checkin["start"] == ist(25, 19)


def test_todo_lifecycle_moves_exactly_one_event(scheduler, sync, coaching, owner, clock, fake):
    sync.connect(owner, "Assistant", "c1")
    item = todo(coaching, owner, "Pay the bill", ist(22, 12), "t1")
    scheduler.tick(owner, clock.now())
    events = assistant_events(fake)
    assert list(events) == [item["id"]]
    assert events[item["id"]]["start"] == ist(22, 12)
    assert events[item["id"]]["title"] == "Pay the bill"

    moved = coaching.reschedule(owner, item["id"], ist(22, 17), item["revision"], "m1")
    scheduler.tick(owner, clock.now())
    events = assistant_events(fake)
    assert list(events) == [item["id"]]
    assert events[item["id"]]["start"] == ist(22, 17)

    coaching.transition(owner, item["id"], "dropped", moved["revision"], "d1")
    scheduler.tick(owner, clock.now())
    assert assistant_events(fake) == {}
    # Only the dedicated calendar was touched, and it was created once.
    assert fake.calendars == {"primary": "Abhishek", fake.assistant_id: "Assistant"}
    assert {call[1] for call in fake.calls if call[0] != "ensure_calendar"} == {fake.assistant_id}
    assert len([c for c in fake.calls if c[0] == "create_calendar"]) == 1


def test_retries_never_duplicate_events(scheduler, sync, coaching, owner, clock, fake):
    sync.connect(owner, "Assistant", "c1")
    todo(coaching, owner, "One", ist(22, 12), "t1")
    todo(coaching, owner, "Two", ist(22, 13), "t2")
    fake.fail_writes = {2}  # the second write fails, as if the network dropped
    scheduler.tick(owner, clock.now())
    assert len(assistant_events(fake)) == 1
    scheduler.tick(owner, clock.now())
    scheduler.tick(owner, clock.now())
    assert sorted(e["title"] for e in assistant_events(fake).values()) == ["One", "Two"]
    upserts = [c for c in fake.calls if c[0] == "upsert_event"]
    # One failed, then each event (the two to-dos and the check-in) written once; no rewrites.
    assert len(upserts) == 4


def test_disconnect_stops_writes_and_keeps_records(scheduler, sync, coaching, owner, clock, fake):
    sync.connect(owner, "Assistant", "c1")
    todo(coaching, owner, "One", ist(22, 12), "t1")
    scheduler.tick(owner, clock.now())
    calls = len(fake.calls)
    sync.disconnect(owner, "c2")
    todo(coaching, owner, "Two", ist(22, 13), "t2")
    scheduler.tick(owner, clock.now())
    assert len(fake.calls) == calls
    assert sync.status(owner) == {"connected": False, "calendar_name": None}
    assert len(coaching.list_actions(owner, "workspace-a")) == 2
    assert len([r for r in scheduler.list(owner) if r.target_kind == "action"]) == 2


def test_not_connected_writes_nothing(scheduler, coaching, owner, clock, fake):
    todo(coaching, owner, "One", ist(22, 12), "t1")
    scheduler.tick(owner, clock.now())
    assert fake.calls == []


# The Google adapter, against recorded Calendar API responses.


def ok(body: dict, status: str = "200") -> tuple[dict, str]:
    return {"status": status}, json.dumps(body)


def google(responses: list) -> tuple[GoogleCalendar, HttpMockSequence]:
    http = HttpMockSequence(responses)
    service = build("calendar", "v3", http=http, static_discovery=True)
    return GoogleCalendar(service, calendar_id=None, timezone="Asia/Kolkata"), http


def test_google_creates_only_the_assistant_calendar():
    calendar, http = google([ok({"id": "assist@group.calendar.google.com"})])
    assert calendar.ensure_calendar() == "assist@group.calendar.google.com"
    assert calendar.ensure_calendar() == "assist@group.calendar.google.com"  # cached
    [(uri, method, body, _)] = http.request_sequence
    assert method == "POST" and urlsplit(uri).path.endswith("/calendars")
    assert json.loads(body)["summary"] == "Assistant"


def test_google_upsert_uses_a_stable_event_id():
    key = "0123456789abcdef0123456789abcdef"
    calendar, http = google(
        [
            ok({"error": {"code": 404}}, status="404"),  # update: not there yet
            ok({"id": event_id_for(key)}),  # insert
            ok({"id": event_id_for(key)}),  # retry: update succeeds, no second insert
        ]
    )
    calendar.calendar_id = "assist@group.calendar.google.com"
    start = ist(22, 12)
    assert calendar.upsert_event(key, "Pay the bill", start, None) == event_id_for(key)
    calendar.upsert_event(key, "Pay the bill", start, None)
    methods = [(m, urlsplit(u).path) for u, m, _, _ in http.request_sequence]
    assert [m for m, _ in methods] == ["PUT", "POST", "PUT"]
    assert all("/calendars/assist%40group.calendar.google.com/" in p for _, p in methods)
    inserted = json.loads(http.request_sequence[1][2])
    assert inserted["id"] == event_id_for(key)
    assert inserted["start"]["dateTime"] == start.isoformat()


def test_google_delete_tolerates_a_missing_event():
    calendar, http = google([ok({"error": {"code": 410}}, status="410")])
    calendar.calendar_id = "assist@group.calendar.google.com"
    calendar.delete_event("0123456789abcdef0123456789abcdef")
    assert http.request_sequence[0][1] == "DELETE"


def test_event_ids_are_valid_google_ids():
    event_id = event_id_for("0123456789abcdef0123456789abcdef")
    assert set(event_id) <= set("abcdefghijklmnopqrstuv0123456789")
    assert 5 <= len(event_id) <= 1024


def test_scope_is_the_narrowest_one():
    assert SCOPES == ["https://www.googleapis.com/auth/calendar.app.created"]


# Routes: connect hands back an auth URL; the callback checks its state.


class FakeOAuth:
    def __init__(self) -> None:
        self.exchanged: list[str] = []
        self.revoked = 0

    def authorization_url(self, state: str) -> tuple[str, str | None]:
        return f"https://accounts.google.com/o/oauth2/auth?state={state}", "verifier"

    def exchange(self, code: str, code_verifier: str | None) -> None:
        self.exchanged.append(code)

    def revoke(self) -> None:
        self.revoked += 1


def test_calendar_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    oauth = FakeOAuth()
    app.state.services.calendar.oauth = oauth
    app.state.services.calendar.port_factory = lambda ctx: FakeCalendar()
    with TestClient(app) as client:
        assert client.get("/api/v1/calendar").json() == {
            "connected": False,
            "calendar_name": None,
        }
        started = client.post(
            "/api/v1/calendar/connect", json={"request_id": "c1"}, headers=HEADERS
        )
        assert started.status_code == 200
        state = parse_qs(urlsplit(started.json()["auth_url"]).query)["state"][0]
        forged = client.get("/api/v1/calendar/callback", params={"code": "x", "state": "nope"})
        assert forged.status_code == 403
        assert oauth.exchanged == []
        done = client.get("/api/v1/calendar/callback", params={"code": "abc", "state": state})
        assert done.status_code == 200
        assert oauth.exchanged == ["abc"]
        assert client.get("/api/v1/calendar").json() == {
            "connected": True,
            "calendar_name": "Assistant",
        }
        replay = client.get("/api/v1/calendar/callback", params={"code": "abc", "state": state})
        assert replay.status_code == 403  # a state is good for one use
        gone = client.request(
            "DELETE", "/api/v1/calendar", json={"request_id": "c2"}, headers=HEADERS
        )
        assert gone.status_code == 200
        assert oauth.revoked == 1
        assert client.get("/api/v1/calendar").json()["connected"] is False


def test_connect_without_google_setup_explains(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/calendar/connect", json={"request_id": "c1"}, headers=HEADERS
        )
        assert response.status_code == 422
        assert response.json()["code"] == "calendar_not_configured"
