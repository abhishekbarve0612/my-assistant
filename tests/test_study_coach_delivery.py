import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from fastapi.testclient import TestClient
from oauthlib.oauth2.rfc6749.parameters import parse_token_response

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.study_coach import email as email_module
from assistant.study_coach import jobs
from assistant.study_coach import service as service_module
from assistant.study_coach.delivery import StudyCoachDeliveries, _current_kind
from assistant.study_coach.email import StudyEmailService, study_mail_oauth
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.vault import EncryptedStudyVault
from model_fakes import DONE, GatedModel, text
from test_study_coach_teaching import lesson


class MemoryKeys:
    def __init__(self):
        self.values = {}

    def get(self, owner_id):
        return self.values.get(owner_id)

    def set(self, owner_id, key):
        self.values[owner_id] = key

    def delete(self, owner_id):
        self.values.pop(owner_id, None)


class FakeTelegram:
    def __init__(self, fail=False):
        self.messages = []
        self.fail = fail

    def send(self, chat_id, text):
        self.messages.append((chat_id, text))
        if self.fail:
            raise TimeoutError("response lost after send")


def initialized_coach(db, clock, owner):
    coach = StudyCoachService(db, clock, EncryptedStudyVault(db, MemoryKeys(), clock.now))
    setup = coach.setup(owner)
    coach.confirm_recovery(owner, setup["recovery_key"])
    track = coach.create_track(
        owner,
        {
            "title": "System design prep",
            "goal": "Prepare for a systems design interview",
            "target_date": "2026-11-21",
            "weekly_minutes": 300,
            "subscription_ids": [],
        },
        "track-1",
    )
    proposal = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Review caching",
            "finish_condition": "Explain a cache-invalidation trade-off",
            "minutes": 45,
        },
        "milestone-1",
    )
    coach.review_milestone(owner, proposal["id"], {"state": "accepted"}, "review-1")
    coach.settings(
        owner,
        {
            "enabled": True,
            "channels": {"telegram": True, "email": False},
            "availability": {"thu": 60},
        },
    )
    with db.write() as conn:
        conn.execute(
            "INSERT INTO telegram_links (owner_id, chat_id, linked_at) VALUES (?, 42, ?)",
            (owner.owner_id, clock.now().isoformat()),
        )
    return coach


def deliveries_for(db, clock, coach, telegram):
    email = StudyEmailService(db, clock, coach)
    return StudyCoachDeliveries(db, clock, coach, email, telegram, "http://127.0.0.1:8000")


def test_study_gmail_requests_the_email_scope_google_returns(tmp_path):
    credentials = tmp_path / "client.json"
    credentials.write_text(json.dumps({"web": {
        "client_id": "test.apps.googleusercontent.com", "client_secret": "test",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }}))
    oauth = study_mail_oauth(credentials, "http://127.0.0.1/callback", tmp_path)
    url, _ = oauth.authorization_url("test-state")
    requested = parse_qs(urlsplit(url).query)["scope"][0]
    granted = " ".join((
        "https://www.googleapis.com/auth/gmail.send",
        "https://www.googleapis.com/auth/gmail.readonly",
        "openid", "https://www.googleapis.com/auth/userinfo.email",
    ))
    assert parse_token_response(json.dumps({
        "access_token": "test-token", "token_type": "Bearer", "scope": granted,
    }), scope=requested)["access_token"] == "test-token"


def test_google_callback_connects_and_a_fresh_note_can_send(tmp_path, clock, monkeypatch):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    db, services = app.state.db, app.state.services
    owner = services.identity.local_context()
    coach = initialized_coach(db, clock, owner)
    client_secrets = tmp_path / "test-client.json"
    client_secrets.write_text(json.dumps({"web": {
        "client_id": "test.apps.googleusercontent.com", "client_secret": "test",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }}))

    def google_token(self, method, url, **kwargs):
        assert method == "POST" and url == "https://oauth2.googleapis.com/token"
        response = requests.Response()
        response.request = requests.Request(method, url).prepare()
        response.status_code = 200
        response._content = json.dumps({
            "access_token": "test-token", "refresh_token": "test-refresh",
            "token_type": "Bearer", "expires_in": 3600,
            "scope": "openid https://www.googleapis.com/auth/userinfo.email "
            "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.readonly",
        }).encode()
        return response

    def verified_account(credentials):
        assert credentials.token == "test-token"
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"email": "owner@example.com", "email_verified": true}'
        return SimpleNamespace(get=lambda *args, **kwargs: response)

    monkeypatch.setattr(requests.sessions.Session, "request", google_token)
    monkeypatch.setattr(email_module, "AuthorizedSession", verified_account)
    sent = []

    def send(recipient, subject, body):
        sent.append((recipient, subject, body))
        return "test-provider-ref"

    email = StudyEmailService(db, clock, coach, sender_factory=lambda: SimpleNamespace(send=send),
        oauth=study_mail_oauth(client_secrets, "http://127.0.0.1/callback", tmp_path))
    model = GatedModel([text(json.dumps(lesson("continue", ""))), DONE])
    model.capabilities = replace(model.capabilities, live=True)
    services.study_coach = coach
    services.study_email = email
    services.study_deliveries = StudyCoachDeliveries(
        db, clock, coach, email, None, "http://localhost", models={"conversation": model},
    )
    with TestClient(app, headers={"X-Assistant-Request": "1"}) as client:
        root = "/api/v1/study-coach"
        start = client.post(f"{root}/email/connect", json={"request_id": "connect"})
        state = parse_qs(urlsplit(start.json()["auth_url"]).query)["state"][0]
        callback = client.get(
            f"{root}/email/callback", params={"state": state, "code": "test-code"}
        )
        assert callback.status_code == 200, callback.text
        assert client.get(f"{root}/email").json()["state"] == "connected"
        track_id = coach.data(owner)["tracks"][0]["id"]
        note = client.post(f"{root}/deliveries/send-now", json={
            "track_id": track_id, "request_id": "fresh",
        })
        assert note.status_code == 200, note.text
        assert note.json()["state"] == "sent"
    assert len(sent) == 1 and sent[0][0] == "owner@example.com"


async def test_requested_email_uses_completed_work_and_leaves_reminders_alone(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    track = coach.data(owner)["tracks"][0]
    coach.settings(owner, {"enabled": False, "availability": {"fri": 30}})
    coach.record_report(
        owner, track_id=track["id"], outcome="done", reason="none",
        reason_text="I traced two invalidation cases.", source="app",
        local_date="2026-10-22", request_id="completed-today",
    )
    coach.set_verified_email(owner, "owner@example.com")

    class RecordingSender:
        calls = []

        def send(self, recipient, subject, body):
            self.calls.append((recipient, subject, body))
            return "fake-provider-ref"

    sender = RecordingSender()
    email = StudyEmailService(db, clock, coach, sender_factory=lambda: sender)
    with db.write() as conn:
        conn.execute(
            "INSERT INTO study_mail_links (owner_id, state, updated_at) VALUES (?, 'connected', ?)",
            (owner.owner_id, clock.now().isoformat()),
        )
    extra = lesson("new", "Try one retry scenario", minutes=1)
    extra["letter"] = {"subject": "An optional follow-up", "body": "Nicely done on caching."}
    model = GatedModel([text(json.dumps(extra)), DONE])
    model.capabilities = replace(model.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, email, None, "http://localhost", models={"conversation": model},
    )
    result, repeated = await asyncio.gather(
        deliveries.prepare_and_send_now(owner, track["id"], "send-once"),
        deliveries.prepare_and_send_now(owner, track["id"], "send-once"),
    )
    assert repeated == result
    assert model.dispatches == 1
    assert result["kind"] == "on_demand" and result["state"] == "sent"
    ((recipient, subject, body),) = sender.calls
    assert (recipient, subject) == ("owner@example.com", "An optional follow-up")
    assert body.startswith("Nicely done on caching.")
    context = json.loads(model.requests[0].system_text("volatile").split("\n", 1)[1])
    assert context["occasion"] == "requested"
    assert [item["kind"] for item in coach.data(owner)["assignments"]] == ["extra"]
    assert result["assignment_id"] == coach.data(owner)["assignments"][0]["id"]
    assert coach.settings(owner)["enabled"] is False
    assert coach.add_pending_reply(
        owner, delivery_id=result["id"], message_id="fresh-note-reply", text="Done.",
    )
    assert coach.data(owner)["pending_replies"][0]["track_id"] == track["id"]


async def test_fresh_email_can_use_preparation_discussion_before_coaching_starts(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    coach.settings(owner, {"enabled": False})
    discussion = coach.new_discussion(owner, "setup")["discussion_id"]
    coach.save_discussion(
        owner, user_text="My Algorithms course starts tomorrow. I'd like to do a little pre-work.",
        assistant_text="We can look at a small first step.", wording="model", request_id="discuss",
        discussion_id=discussion,
    )
    coach.set_verified_email(owner, "owner@example.com")
    with db.write() as conn:
        conn.execute(
            "INSERT INTO study_mail_links (owner_id, state, updated_at) VALUES (?, 'connected', ?)",
            (owner.owner_id, clock.now().isoformat()),
        )

    class Sender:
        def send(self, recipient, subject, body):
            assert "optional warm-up" in body
            return "fake-provider-ref"

    email = StudyEmailService(db, clock, coach, sender_factory=Sender)
    warm_up = lesson("continue", "")
    warm_up["letter"] = {
        "subject": "A short warm-up before tomorrow",
        "body": "For an optional warm-up, pick a familiar exercise and sketch your first approach.",
    }
    model = GatedModel([text(json.dumps(warm_up)), DONE])
    model.capabilities = replace(model.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, email, None, "http://localhost", models={"conversation": model},
    )
    note = await deliveries.prepare_and_send_now(owner, None, "prework", discussion_id=discussion)
    assert note["state"] == "sent" and note["track_id"] is None
    context = model.requests[0].system_text("volatile")
    assert "Algorithms course starts tomorrow" in context
    assert "System design prep" not in context


def test_unread_reply_holds_the_note_and_a_missing_teacher_resends_the_open_assignment(
    db, clock, owner
):
    coach = initialized_coach(db, clock, owner)
    track = coach.data(owner)["tracks"][0]
    now = clock.now().isoformat()

    def seed(document):
        document["assignments"].append({
            "id": "a1", "track_id": track["id"], "kind": "daily", "state": "not_done",
            "title": "Sketch a URL shortener", "what": "Draw the write path.",
            "finish_condition": "A diagram you can explain.", "minutes": 30, "problems": [],
            "reports": [], "issued": ["2026-10-21"],
        })
        document["pending_replies"].append({
            "id": "r1", "delivery_id": "d", "track_id": track["id"], "text": "pause please",
            "sent_at": now, "received_at": now,
        })
        return document

    coach.vault.update(owner.owner_id, seed)
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    assert telegram.messages == []

    coach.vault.update(owner.owner_id, lambda document: {**document, "pending_replies": []})
    deliveries.tick_owner(owner, clock.now())

    ((_, body),) = telegram.messages
    assert "Sketch a URL shortener" in body
    assert coach.deliveries(owner)[0]["assignment_id"] == "a1"


@pytest.mark.asyncio
async def test_teacher_letter_is_sent_once_and_a_check_in_becomes_the_reset_letter(
    db, clock, owner, monkeypatch
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    queue = JobService(db, clock)
    coach.jobs = queue
    decisions = [lesson(minutes=30), lesson("check_in", "")]
    decisions[1]["letter"] = {"subject": "Can we talk?", "body": "What is getting in the way?"}

    async def teach(job, runtime, name, message, *, inputs=None, volatile=""):
        assert name == "study_teacher" and inputs["needs_assignment"]
        return SimpleNamespace(data=decisions.pop(0))

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", teach)
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    assert telegram.messages == []
    assert await run_once(queue, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    ((_, morning),) = telegram.messages
    assert morning.startswith("A note.") and morning.endswith("http://127.0.0.1:8000/study-coach")
    assert coach.today(owner)["assignment"]["title"] == "Sketch a URL shortener"

    clock.advance(days=1)
    deliveries.tick_owner(owner, clock.now())
    assert await run_once(queue, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    assert telegram.messages[-1][1].startswith("What is getting in the way?")
    assert coach.deliveries(owner)[-1]["kind"] == "reset"
    assert coach.data(owner)["tracks"][0]["status"] == "replan_needed"


def test_schedule_selects_only_the_current_message_after_sleep():
    assert _current_kind(datetime.strptime("07:59", "%H:%M").time(), "08:00", "20:00") is None
    assert _current_kind(datetime.strptime("08:00", "%H:%M").time(), "08:00", "20:00") == "morning"
    assert _current_kind(datetime.strptime("20:00", "%H:%M").time(), "08:00", "20:00") == "evening"


def test_repeated_worker_ticks_send_once_and_telegram_has_checkin_commands(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    assert len(telegram.messages) == 1
    assert telegram.messages[0][0] == 42
    assert "Review caching" in telegram.messages[0][1]
    assert "/study completed" not in telegram.messages[0][1]
    assert coach.deliveries(owner)[0]["state"] == "sent"


def test_uncertain_telegram_send_is_not_retried_and_unknown_cannot_be_manual_retry(
    db, clock, owner
):
    coach = initialized_coach(db, clock, owner)
    telegram = FakeTelegram(fail=True)
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    records = coach.deliveries(owner)
    assert len(telegram.messages) == 1
    assert len(records) == 1 and records[0]["state"] == "unknown"
    with pytest.raises(DomainError, match="unknown send is never retried"):
        deliveries.retry(owner, records[0]["id"], "retry-unknown-1")


def test_after_both_windows_only_evening_catchup_is_sent(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)
    after_both = datetime(2026, 10, 22, 16, 0, tzinfo=UTC)

    deliveries.tick_owner(owner, after_both)

    assert len(telegram.messages) == 1
    assert "How did it go" in telegram.messages[0][1]
    assert coach.deliveries(owner)[0]["kind"] == "evening"


def test_quiet_hours_defer_delivery_until_they_end(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, datetime(2026, 10, 22, 17, 0, tzinfo=UTC))
    assert telegram.messages == []
    assert coach.deliveries(owner) == []

    deliveries.tick_owner(owner, datetime(2026, 10, 23, 2, 30, tzinfo=UTC))
    assert len(telegram.messages) == 1
    assert coach.deliveries(owner)[0]["kind"] == "morning"


def test_daily_silence_starts_one_reset_then_four_weekly_notes(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)
    coach.settings(
        owner,
        {
            "availability": dict.fromkeys(
                ("mon", "tue", "wed", "thu", "fri", "sat", "sun"),
                40,
            )
        },
    )
    start = datetime(2026, 10, 22, 15, 0, tzinfo=UTC)
    for offset in range(10):
        deliveries.tick_owner(owner, start + timedelta(days=offset))
    for offset in range(10, 60):
        deliveries.tick_owner(owner, start + timedelta(days=offset))

    records = coach.deliveries(owner)
    assert [r["kind"] for r in records] == ["evening"] * 10 + ["reset"] + ["weekly"] * 4
    assert coach.data(owner)["tracks"][0]["status"] == "paused"
    assert coach.data(owner)["checkins"] == []
    assert all("Review caching" not in message for _, message in telegram.messages[-5:])
