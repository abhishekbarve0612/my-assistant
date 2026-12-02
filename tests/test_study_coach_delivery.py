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
from assistant.study_coach.delivery import StudyCoachDeliveries
from assistant.study_coach.email import StudyEmailService, StudyMailUnknown, study_mail_oauth
from assistant.study_coach.selection import schedule_kind
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.vault import EncryptedStudyVault
from assistant.telegram.service import TelegramBridge, TelegramLinks
from assistant.workspaces.service import WorkspaceService
from model_fakes import DONE, GatedModel, make_service, text
from test_study_coach_teaching import lesson, teacher_problems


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


def prepare_teacher_letter(coach, owner, data, *, occasion="morning"):
    today = coach.today(owner)["local_date"]
    track = coach.data(owner)["tracks"][0]
    slot = f"{today}:{occasion}"
    assert coach.save_teacher_letter(
        owner, track["id"], data, revision=track["revision"], slot=slot, occasion=occasion,
        local_date=today, links=[], problems=[], request_id=slot,
    )
    return coach.data(owner)["prepared"][slot]["assignment_id"]


class StudyMailRecorder:
    def __init__(self):
        self.messages = []

    def send(self, ctx, recipient, subject, body, *, delivery_id):
        self.messages.append(body)
        return delivery_id

    def status(self, ctx):
        return {"state": "connected"}

    def poll_replies(self, ctx, **kwargs):
        pass


def email_deliveries(db, clock, coach, owner):
    coach.settings(owner, {"channels": {"email": True, "telegram": False}})
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()
    return StudyCoachDeliveries(db, clock, coach, mail, None, "http://localhost"), mail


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


async def test_fresh_email_reads_a_newly_fetched_reply_before_writing(
    db, clock, owner, monkeypatch,
):
    coach = initialized_coach(db, clock, owner)
    coach.jobs = JobService(db, clock)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()
    first = lesson(title="Trace the caching path", minutes=1)
    first["letter"]["body"] = "Trace the caching path before looking at your notes."
    second = lesson("continue", "")
    second["letter"]["body"] = "Good work tracing that path. Hold on to the example."
    teacher = GatedModel([text(json.dumps(first)), DONE], [text(json.dumps(second)), DONE])
    report = {
        "outcome": "done", "reason": "none", "reason_text": "", "requests": [],
        "wants_conversation": False, "summary": "Finished tracing the caching path.",
    }
    reader = GatedModel([text(json.dumps(report)), DONE])
    for model in (teacher, reader):
        model.capabilities = replace(model.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost",
        models={"conversation": teacher, "light": reader},
    )
    prior = await deliveries.prepare_and_send_now(owner, track_id, "last-night")
    clock.advance(days=1)

    def fetch_reply(ctx, **kwargs):
        assert kwargs["requested"] and kwargs["track_id"] == track_id
        coach.add_pending_reply(
            ctx, delivery_id=prior["id"], message_id="new-mail-reply",
            text="I finished the exercise.", requested=True,
        )

    monkeypatch.setattr(mail, "poll_replies", fetch_reply)
    latest = await deliveries.prepare_and_send_now(owner, track_id, "this-morning")

    assert reader.dispatches == 1
    context = json.loads(teacher.requests[1].system_text("volatile").split("\n", 1)[1])
    assignment, = context["assignments"]
    assert assignment["id"] == prior["assignment_id"]
    assert assignment["state"] == "done"
    assert assignment["reports"][0]["outcome"] == "done"
    assert coach.data(owner)["pending_replies"] == []
    assert latest["body"].startswith(second["letter"]["body"])


@pytest.mark.parametrize("notebook", ["", "Old impression: the diagram is still incomplete."])
async def test_fresh_email_rebuilds_context_from_older_study_records(db, clock, owner, notebook):
    coach = initialized_coach(db, clock, owner)
    track = coach.data(owner)["tracks"][0]
    today = coach.today(owner)["local_date"]
    coach.set_verified_email(owner, "self@example.com")
    first = prepare_teacher_letter(coach, owner, lesson(title="Trace the caching path"))
    coach.record_report(
        owner, track_id=track["id"], outcome="done", reason="none", reason_text="Diagram drawn.",
        source="app", local_date=today, request_id="finish-first",
    )
    clock.advance(days=1)
    shelved = prepare_teacher_letter(coach, owner, lesson(title="Explore cache expiry"))
    clock.advance(days=1)
    open_work = prepare_teacher_letter(
        coach, owner, lesson("reframe", "Compare eviction policies", set_aside_ids=[shelved]),
    )
    coach.apply_changes(owner, track["id"], [{"kind": "pause", "explicit": True}], "pause")
    clock.advance(days=1)
    coach.update_track(owner, track["id"], {"status": "active"}, "resume")
    coach.save_discussion(
        owner, track_id=track["id"], user_text="Use examples in Java.",
        assistant_text="Understood.", wording="model", request_id="original-preference",
    )
    next_discussion = coach.new_discussion(owner, "another-discussion")["discussion_id"]
    for i in range(10):
        coach.save_discussion(
            owner, track_id=track["id"], user_text=f"Follow-up {i}",
            assistant_text=f"Answer {i}", wording="model", request_id=f"turn-{i}",
            discussion_id=next_discussion,
        )
        prepare_teacher_letter(
            coach, owner, lesson(title=f"Optional note {i}", minutes=1), occasion="requested",
        )
        clock.advance(days=1)

    def seed(document):
        document["tracks"][0]["notebook"] = notebook
        if notebook:
            document["receipts"][:0] = [
                {"id": "track.update:older-pause", "result": {
                    "id": track["id"], "status": "paused",
                    "updated_at": "2026-10-20T08:00:00+00:00",
                }},
                {"id": "direction.resume:older-resume", "result": {
                    "id": track["id"], "status": "active",
                    "updated_at": "2026-10-21T08:00:00+00:00",
                }},
            ]
        return document

    coach.vault.update(owner.owner_id, seed)
    model = GatedModel([text(json.dumps(lesson("continue", ""))), DONE])
    model.capabilities = replace(model.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, StudyMailRecorder(), None, "http://localhost",
        models={"conversation": model},
    )
    result = await deliveries.prepare_and_send_now(owner, track["id"], "fresh")

    assert result["state"] == "sent"
    context = json.loads(model.requests[0].system_text("volatile").split("\n", 1)[1])
    assert {item["id"] for item in context["assignments"]}.isdisjoint({first, shelved, open_work})
    assert "Use examples in Java." not in str(context["recent_discussion"])
    brief = context["study_history"]
    finished, = [item for item in brief["completed"] if item["id"] == first]
    assert finished["reported_on"] == today and finished["note"] == "Diagram drawn."
    assert any(item["id"] == shelved for item in brief["set_aside"])
    assert any(item["id"] == open_work for item in brief["open"])
    expected = ["paused", "active"] * (2 if notebook else 1)
    assert [event["status"] for event in brief["schedule"]["changes"]] == expected
    assert brief["schedule"]["status"] == "active"
    assert any(item["text"] == "Use examples in Java." for item in brief["earlier_owner_notes"])


@pytest.mark.parametrize("alternative", [True, False])
async def test_fresh_email_does_not_reassign_a_recent_problem_in_new_words(
    db, clock, owner, alternative,
):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.apply_changes(owner, track_id, [{
        "kind": "goal", "goal": "Practice DSA problems", "title": "DSA", "explicit": True,
    }], "dsa-goal")
    coach.set_verified_email(owner, "self@example.com")
    problems = [("two-sum", "Two Sum")]
    if alternative:
        problems.append(("contains-duplicate", "Contains Duplicate"))
    coach.add_practice_list(
        owner, track_id=track_id, discussion_id=None, title="Practice",
        problems=[
            {"id": slug, "title": title, "url": f"https://leetcode.com/problems/{slug}/",
             "difficulty": "Easy", "topics": "arrays"}
            for slug, title in problems
        ],
        url=None, request_id="practice",
    )
    mail = StudyMailRecorder()
    first = lesson(title="Three-minute recall", minutes=3, problem_ids=["two-sum"])
    first["letter"]["body"] = "Write a plan for Two Sum and work for three minutes."
    repeated = lesson(title="Short warm-up", minutes=3, problem_ids=["two-sum"])
    repeated["letter"]["body"] = "Speak your approach to Two Sum and give it three minutes."
    revised = (
        lesson(title="Recall on a different problem", minutes=3, problem_ids=["contains-duplicate"])
        if alternative else lesson("continue", "")
    )
    revised["letter"]["body"] = (
        "Try Contains Duplicate and explain your first move."
        if alternative else "What would tell you that your Two Sum plan is sound?"
    )
    if alternative:
        revised["assignment"]["what"] = "Compare a frequency map with a set for membership."
        revised["assignment"]["finish_condition"] = "Explain which one can stop earlier."
    model = GatedModel(*([text(json.dumps(draft)), DONE] for draft in (first, repeated, revised)))
    model.capabilities = replace(model.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": model},
    )
    await deliveries.prepare_and_send_now(owner, track_id, "earlier")
    clock.advance(minutes=30)
    new = await deliveries.prepare_and_send_now(owner, track_id, "fresh")

    assert model.dispatches == 3
    assert new["body"].startswith(revised["letter"]["body"])
    assert "leetcode.com/problems/two-sum/" not in new["body"]
    assert bool(new["assignment_id"]) == alternative


async def test_fresh_email_uses_yesterdays_telegram_report_and_rejects_a_problem_swap(
    db, clock, owner,
):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.apply_changes(owner, track_id, [{
        "kind": "goal", "goal": "Practice DSA problems", "title": "DSA", "explicit": True,
    }], "dsa-goal")
    coach.set_verified_email(owner, "self@example.com")
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    mail = StudyMailRecorder()
    bot = FakeTelegram()
    bridge = TelegramBridge(
        bot, TelegramLinks(db, clock), make_service(db, clock, GatedModel()),
        WorkspaceService(db, clock), coach,
    )
    anagram = lesson(title="Valid Anagram", minutes=3, problem_ids=["valid-anagram"])
    anagram["letter"]["body"] = "Use a frequency map on Valid Anagram."
    warmup = lesson(title="Two Sum warm-up", minutes=3, problem_ids=["two-sum"])
    warmup["letter"]["body"] = (
        "For today's warm-up, explain your plan for Two Sum before touching the code. "
        "Spend three minutes on the problem, then write down an insight and one sticking point."
    )
    repeat = lesson(
        title="Contains Duplicate warm-up", minutes=3, problem_ids=["contains-duplicate"],
    )
    repeat["letter"]["body"] = (
        "Start with Contains Duplicate. Say your approach aloud, then give yourself a short "
        "three-minute attempt. Jot down the part that clicked and what remains confusing."
    )
    next_note = lesson("continue", "")
    next_note["letter"]["body"] = "What makes a frequency map a better fit here than sorting?"
    model = GatedModel(*([text(json.dumps(draft)), DONE] for draft in (
        anagram, warmup, repeat, next_note,
    )))
    model.capabilities = replace(model.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": model},
    )
    yesterday = await deliveries.prepare_and_send_now(owner, track_id, "yesterday")
    await bridge.handle({"update_id": 300, "message": {
        "chat": {"type": "private", "id": 42},
        "text": "/study done Valid Anagram. The counts match in both directions.",
    }})
    for update_id, message in (
        (301, "I solved Valid Anagrams with a frequency map."),
        (302, "A private message unrelated to coaching."),
    ):
        await bridge.handle({"update_id": update_id, "message": {
            "chat": {"type": "private", "id": 42}, "text": message,
        }})
    coach.save_discussion(
        owner, track_id=track_id, user_text="The frequency map explanation clicked.",
        assistant_text="Keep the invariant in mind.", wording="model", request_id="yesterday-chat",
    )
    clock.advance(days=1)
    today = await deliveries.prepare_and_send_now(owner, track_id, "this-morning")
    await bridge.handle({"update_id": 303, "message": {
        "chat": {"type": "private", "id": 42}, "text": "/study done Two Sum",
    }})
    new = await deliveries.prepare_and_send_now(owner, track_id, "fresh")

    assert new["body"].startswith(next_note["letter"]["body"])
    assert len(mail.messages) == 3 and model.dispatches == 4
    context = json.loads(model.requests[2].system_text("volatile").split("\n", 1)[1])
    finished, two_sum = context["study_history"]["completed"]
    assert finished["id"] == yesterday["assignment_id"]
    assert two_sum["id"] == today["assignment_id"]
    assert {item["id"] for item in context["practice_problems"]}.isdisjoint({
        "valid-anagram", "two-sum",
    })
    assert finished["note"] == "Valid Anagram. The counts match in both directions"
    assert any(item["source"] == "telegram" for item in context["study_history"]["checkins"])
    assert any(
        item["at"].startswith(yesterday["local_date"]) for item in context["recent_discussion"]
    )
    assert [
        item["text"] for item in context["recent_discussion"] if item["source"] == "telegram"
    ] == ["I solved Valid Anagrams with a frequency map."]
    assert "A private message unrelated to coaching." not in str(context)


async def test_plain_telegram_completion_is_saved_before_a_fresh_note(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.apply_changes(owner, track_id, [{
        "kind": "goal", "goal": "Practice DSA problems", "title": "DSA", "explicit": True,
    }], "dsa-goal")
    coach.set_verified_email(owner, "self@example.com")
    track = coach.track(owner, track_id)
    day = coach.today(owner)["local_date"]
    work = lesson(title="Valid Anagram", minutes=3, problem_ids=["valid-anagram"])
    coach.save_teacher_letter(
        owner, track_id, work, revision=track["revision"], slot=f"{day}:morning",
        occasion="morning", local_date=day, links=[],
        problems=[{"id": "valid-anagram", "title": "Valid Anagram"}], request_id="morning",
    )
    bridge = TelegramBridge(
        FakeTelegram(), TelegramLinks(db, clock), make_service(db, clock, GatedModel()),
        WorkspaceService(db, clock), coach,
    )
    message = "I finished Valid Anagrams. I checked mismatched counts in both directions."
    await bridge.handle({"update_id": 401, "message": {
        "chat": {"type": "private", "id": 42}, "text": message,
    }})
    clock.advance(days=1)
    reading = {
        "outcome": "done", "reason": "none", "reason_text": "Checked mismatched counts.",
        "summary": "Finished Valid Anagram.", "requests": [], "wants_conversation": False,
    }
    next_note = lesson("continue", "")
    next_note["letter"]["body"] = "The count check you made catches a subtle edge case."
    next_note["notebook"] = "Valid Anagram complete. Checked mismatched counts."
    other = lesson("continue", "")
    other["letter"]["body"] = "When does a set suffice instead of counting?"
    teacher = GatedModel(
        *([text(json.dumps(draft)), DONE] for draft in (reading, next_note, other)),
    )
    teacher.capabilities = replace(teacher.capabilities, live=True)
    mail = StudyMailRecorder()
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": teacher},
    )

    await deliveries.prepare_and_send_now(owner, track_id, "first-fresh")
    await deliveries.prepare_and_send_now(owner, track_id, "second-fresh")

    assert teacher.dispatches == 3 and len(mail.messages) == 2
    assert message in teacher.requests[0].system_text("volatile")
    context = json.loads(teacher.requests[1].system_text("volatile").split("\n", 1)[1])
    assert context["study_history"]["completed"][0]["problems"] == ["Valid Anagram"]
    assert all(item["id"] != "valid-anagram" for item in context["practice_problems"])
    assert any(item["source"] == "telegram" for item in context["study_history"]["checkins"])
    assignment, = coach.data(owner)["assignments"]
    assert assignment["state"] == "done" and len(assignment["reports"]) == 1
    assert coach.track(owner, track_id)["notebook"] == next_note["notebook"]


@pytest.mark.parametrize("revised_by_model", [True, False])
@pytest.mark.parametrize("unknown_send", [False, True])
async def test_distinct_fresh_requests_repair_repeated_prose_before_sending(
    db, clock, owner, monkeypatch, revised_by_model, unknown_send,
):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()
    record_send = mail.send

    def send(*args, **kwargs):
        result = record_send(*args, **kwargs)
        if unknown_send and len(mail.messages) == 1:
            raise StudyMailUnknown("Gmail did not confirm delivery.")
        return result

    monkeypatch.setattr(mail, "send", send)
    first = lesson("continue", "")
    first["letter"]["body"] = "Try describing the caching path aloud."
    revised = lesson("continue", "")
    revised["letter"]["body"] = "Consider what changes if the cache is empty."
    teacher = GatedModel(
        [text(json.dumps(first)), DONE], [text(json.dumps(first)), DONE],
        [text(json.dumps(revised if revised_by_model else first)), DONE],
    )
    teacher.capabilities = replace(teacher.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": teacher},
    )
    prior = await deliveries.prepare_and_send_now(owner, track_id, "last-night")
    assert prior["state"] == ("unknown" if unknown_send else "sent")
    clock.advance(days=1)
    if not revised_by_model:
        with pytest.raises(DomainError, match="couldn't prepare a usable note"):
            await deliveries.prepare_and_send_now(owner, track_id, "this-morning")
        assert len(mail.messages) == 1
        assert teacher.dispatches == 3
        return
    await deliveries.prepare_and_send_now(owner, track_id, "this-morning")

    assert len(mail.messages) == 2
    assert mail.messages[0].startswith(first["letter"]["body"])
    assert mail.messages[1].startswith(revised["letter"]["body"])
    assert teacher.dispatches == 3


@pytest.mark.parametrize("reconnect", [True, False])
async def test_fresh_note_reports_a_failed_reply_refresh_without_sending(
    db, clock, owner, monkeypatch, reconnect,
):
    coach = initialized_coach(db, clock, owner)
    coach.set_verified_email(owner, "self@example.com")
    track_id = coach.data(owner)["tracks"][0]["id"]
    mail = StudyMailRecorder()
    teacher = GatedModel([text(json.dumps(lesson("continue", ""))), DONE])
    teacher.capabilities = replace(teacher.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": teacher},
    )

    def unavailable(*args, **kwargs):
        if reconnect:
            monkeypatch.setattr(mail, "status", lambda ctx: {"state": "needs_reconnect"})
        else:
            raise OSError("Gmail is unavailable")

    monkeypatch.setattr(mail, "poll_replies", unavailable)
    expected = "Reconnect Gmail" if reconnect else "Couldn't check Gmail replies"
    with pytest.raises(DomainError, match=expected):
        await deliveries.prepare_and_send_now(owner, track_id, "fresh")
    assert teacher.dispatches == 0
    assert mail.messages == []


async def test_fresh_note_with_a_changed_direction_is_not_sent_without_its_assignment(
    db, clock, owner,
):
    coach = initialized_coach(db, clock, owner)
    coach.set_verified_email(owner, "self@example.com")
    track_id = coach.data(owner)["tracks"][0]["id"]
    mail = StudyMailRecorder()

    class EditingModel(GatedModel):
        async def stream(self, request):
            coach.apply_changes(owner, track_id, [
                {"kind": "tone", "tone": "direct", "explicit": True},
            ], "edit-during-draft")
            async for event in super().stream(request):
                yield event

    teacher = EditingModel([text(json.dumps(lesson(minutes=1))), DONE])
    teacher.capabilities = replace(teacher.capabilities, live=True)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": teacher},
    )

    with pytest.raises(DomainError, match="study direction changed"):
        await deliveries.prepare_and_send_now(owner, track_id, "fresh")
    assert mail.messages == []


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


@pytest.mark.asyncio
@pytest.mark.parametrize("unsupported", [False, True])
async def test_evening_without_a_report_preserves_the_teachers_grounded_wording(
    db, clock, owner, monkeypatch, unsupported
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    assignment = prepare_teacher_letter(coach, owner, lesson())
    deliveries.tick_owner(owner, clock.now())

    draft = (
        "Nice work today. You finished your exercises." if unsupported
        else "The write path is a useful place to start when you pick this up."
    )

    async def respond(job, runtime, name, message, *, inputs=None, volatile=""):
        if name == "study_evening_grounding":
            assert draft in volatile
            return SimpleNamespace(data={"unsupported_progress": unsupported})
        assert json.loads(volatile.split("\n", 1)[1])["evening_check_in"]["report"] is None
        data = lesson("continue", "")
        data["letter"]["body"] = draft
        return SimpleNamespace(data=data)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", respond)
    clock.advance(hours=10, minutes=30)
    deliveries.tick_owner(owner, clock.now())
    await run_once(coach.jobs, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())

    _, body = mail.messages
    if unsupported:
        assert "Did you get a chance to try" in body
        assert "Nice work" not in body
    else:
        assert body.startswith(draft)
    assert coach.deliveries(owner)[-1]["assignment_id"] == assignment
    if not unsupported:
        def failed(document):
            document["deliveries"][-1]["state"] = "failed"
            return document

        evening = coach.deliveries(owner)[-1]
        coach.vault.update(owner.owner_id, failed)
        deliveries.retry(owner, evening["id"], "retry-grounded-letter")
        assert mail.messages[-1] == body


@pytest.mark.asyncio
@pytest.mark.parametrize(("send_morning", "optional_extra"), [
    (False, False), (True, False), (True, True),
])
async def test_evening_teacher_gets_the_actual_report_for_the_delivered_assignment(
    db, clock, owner, monkeypatch, send_morning, optional_extra,
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    assignment = prepare_teacher_letter(coach, owner, lesson())
    if send_morning:
        deliveries.tick_owner(owner, clock.now())
    track = coach.data(owner)["tracks"][0]
    coach.record_report(
        owner, track_id=track["id"], outcome="partial", reason="difficulty",
        reason_text="I drew the write path and got stuck on replication.",
        source="app", local_date=coach.today(owner)["local_date"], request_id="partial",
    )
    body = "Where did the replication question come up in your write path?"

    async def discuss_report(job, runtime, name, message, *, inputs=None, volatile=""):
        context = json.loads(volatile.split("\n", 1)[1])
        assert context["evening_check_in"] == {
            "assignment_id": assignment,
            "report": {
                "outcome": "partial", "state": "partial", "reason": "difficulty",
                "note": "I drew the write path and got stuck on replication.",
            },
        }
        if optional_extra:
            assert inputs["session_minutes"] == 10
            data = lesson("new", "Trace a failed replica write", minutes=8)
            data["letter"]["body"] = "If you have eight minutes, trace one failed write."
            assert teacher_problems(data, inputs) == []
            assert teacher_problems(lesson(minutes=11), inputs)
            assert teacher_problems(lesson(minutes=8, set_aside_ids=[assignment]), inputs)
            return SimpleNamespace(data=data)
        data = lesson("continue", "")
        data["letter"]["body"] = body
        return SimpleNamespace(data=data)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", discuss_report)
    clock.advance(hours=10, minutes=30)
    deliveries.tick_owner(owner, clock.now())
    assert await run_once(coach.jobs, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())

    if optional_extra:
        assert mail.messages[-1].startswith("If you have eight minutes")
        first, extra = coach.data(owner)["assignments"]
        assert first["id"] == assignment and first["state"] == "partial"
        assert extra["kind"] == "extra"
        assert coach.deliveries(owner)[-1]["assignment_id"] == extra["id"]
        assert coach.today(owner)["assignment"]["id"] == assignment
    else:
        assert mail.messages[-1].startswith(body)
        assert coach.deliveries(owner)[-1]["assignment_id"] == assignment


@pytest.mark.parametrize("older_delivery", [False, True])
def test_late_reply_to_evening_applies_to_the_exercise_in_that_letter(
    db, clock, owner, older_delivery
):
    coach = initialized_coach(db, clock, owner)
    deliveries, _ = email_deliveries(db, clock, coach, owner)
    first = prepare_teacher_letter(coach, owner, lesson(title="Assignment A"))
    deliveries.tick_owner(owner, clock.now())
    clock.advance(hours=10, minutes=30)
    prepare_teacher_letter(coach, owner, lesson("continue", ""), occasion="evening")
    deliveries.tick_owner(owner, clock.now())
    evening = coach.deliveries(owner)[-1]
    if older_delivery:
        def clear_link(document):
            document["deliveries"][-1]["assignment_id"] = None
            return document

        coach.vault.update(owner.owner_id, clear_link)

    clock.advance(hours=13, minutes=30)
    second = prepare_teacher_letter(coach, owner, lesson(title="Assignment B"))
    assert coach.add_pending_reply(
        owner, delivery_id=evening["id"], message_id="late-reply",
        text="I finished yesterday's work.",
    )
    coach.apply_reply_reading(owner, "late-reply", {
        "outcome": "done", "reason": "none", "reason_text": "", "requests": [],
    })

    first_assignment, second_assignment = coach.data(owner)["assignments"]
    assert first_assignment["id"] == first
    assert first_assignment["reports"][-1]["outcome"] == "done"
    assert first_assignment["state"] == "done"
    assert second_assignment["id"] == second
    assert second_assignment["state"] == "assigned"
    assert coach.data(owner)["settings"]["last_reply_date"] == coach.today(owner)["local_date"]


def test_reply_to_a_template_evening_preserves_the_morning_milestone(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    deliveries, _ = email_deliveries(db, clock, coach, owner)
    deliveries.tick_owner(owner, clock.now())
    milestone = coach.deliveries(owner)[-1]["milestone"]["id"]
    clock.advance(hours=10, minutes=30)
    deliveries.tick_owner(owner, clock.now())
    evening = coach.deliveries(owner)[-1]
    assert coach.add_pending_reply(
        owner, delivery_id=evening["id"], message_id="template-reply", text="I reviewed caching."
    )
    result = coach.apply_reply_reading(owner, "template-reply", {
        "outcome": "done", "reason": "none", "reason_text": "", "requests": [],
    })
    assert result["report"]["milestone_id"] == milestone


@pytest.mark.asyncio
async def test_delayed_reply_interprets_tomorrow_from_when_the_owner_wrote_it(
    db, clock, owner, monkeypatch,
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    deliveries, _ = email_deliveries(db, clock, coach, owner)
    deliveries.tick_owner(owner, clock.now())
    morning = coach.deliveries(owner)[-1]
    sent_at = clock.now() + timedelta(hours=12)
    clock.advance(days=1)
    coach.jobs = JobService(db, clock)
    assert coach.add_pending_reply(
        owner, delivery_id=morning["id"], message_id="delayed-cap",
        text="I only have ten minutes tomorrow.", sent_at=sent_at,
    )

    async def interpret(job, runtime, name, message, *, inputs=None, volatile=""):
        metadata = volatile.split("\n", 1)[1].split("\n<owner_reply>", 1)[0]
        assert json.loads(metadata)["reply_sent_date"] == "2026-10-22"
        return SimpleNamespace(data={
            "outcome": "none", "reason": "none", "reason_text": "",
            "requests": [{
                "kind": "time_cap", "date": "2026-10-23", "minutes": 10, "explicit": True,
            }],
        })

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", interpret)
    assert await run_once(coach.jobs, HANDLERS, "test-worker")
    assert coach.today(owner)["session_minutes"] == 10


def test_retry_of_an_unsent_evening_note_also_requires_a_report_to_claim_progress(
    db, clock, owner,
):
    coach = initialized_coach(db, clock, owner)
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    assignment = prepare_teacher_letter(coach, owner, lesson())
    deliveries.tick_owner(owner, clock.now())
    clock.advance(hours=10, minutes=30)
    deliveries.tick_owner(owner, clock.now())
    evening = coach.deliveries(owner)[-1]

    def unsent_old_wording(document):
        document["deliveries"][-1].update(
            state="failed", body="Nice work today. You finished.", subject="You finished today",
        )
        document["deliveries"][-1].pop("grounded_evening", None)
        return document

    coach.vault.update(owner.owner_id, unsent_old_wording)
    result = deliveries.retry(owner, evening["id"], "retry-old-evening")

    assert result["state"] == "sent"
    assert result["assignment_id"] == assignment
    assert "finished" not in result["subject"].lower()
    assert "Nice work" not in mail.messages[-1]
    assert "Did you get a chance to try" in mail.messages[-1]


@pytest.mark.asyncio
@pytest.mark.parametrize("keep_waiting", [False, True])
async def test_reply_to_a_teacher_check_in_gets_a_follow_up_and_can_restart_assignments(
    db, clock, owner, monkeypatch, keep_waiting
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    prepare_teacher_letter(coach, owner, lesson("check_in", ""))
    deliveries.tick_owner(owner, clock.now())
    reset = coach.deliveries(owner)[-1]
    coach.add_pending_reply(
        owner, delivery_id=reset["id"], message_id="reset-reply", text="An example would help."
    )
    coach.apply_reply_reading(owner, "reset-reply", {
        "outcome": "none", "reason": "none", "reason_text": "", "requests": [],
        "summary": "An example would help.", "wants_conversation": True,
    })

    async def respond(job, runtime, name, message, *, inputs=None, volatile=""):
        if name == "study_reply_read":
            return None  # This reply has already been read.
        assert "An example would help." in volatile
        if keep_waiting:
            data = lesson("check_in", "")
            data["letter"]["body"] = "Which step would you like to see in a worked example?"
        else:
            data = lesson("step_back", "Trace one worked example", minutes=15)
            data["letter"]["body"] = "Let's trace one worked example together."
        return SimpleNamespace(data=data)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", respond)
    clock.advance(days=1)
    deliveries.tick_owner(owner, clock.now())
    while await run_once(coach.jobs, HANDLERS, "test-worker"):
        pass
    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    assert len(mail.messages) == 2
    assert "worked example" in mail.messages[-1]
    if keep_waiting:
        assert coach.data(owner)["tracks"][0]["status"] == "replan_needed"
        assert not coach.data(owner)["assignments"]
        return
    assert coach.data(owner)["tracks"][0]["status"] == "active"
    assert coach.today(owner)["assignment"]["title"] == "Trace one worked example"


@pytest.mark.asyncio
async def test_late_follow_up_cannot_restart_assignments_after_its_window(
    db, clock, owner, monkeypatch
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    prepare_teacher_letter(coach, owner, lesson("check_in", ""))
    deliveries.tick_owner(owner, clock.now())
    track = coach.data(owner)["tracks"][0]
    coach.save_discussion(
        owner, user_text="An example would help.", assistant_text="I'll keep that in mind.",
        wording="model", request_id="check-in-response", track_id=track["id"],
    )

    async def respond(job, runtime, name, message, *, inputs=None, volatile=""):
        clock.advance(hours=10, minutes=30)
        return SimpleNamespace(data=lesson("step_back", "Trace one worked example"))

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", respond)
    clock.advance(days=1)
    deliveries.tick_owner(owner, clock.now())
    assert await run_once(coach.jobs, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())

    assert len(mail.messages) == 1
    assert coach.data(owner)["tracks"][0]["status"] == "replan_needed"
    assert coach.data(owner)["assignments"] == []


def test_fallback_does_not_reissue_an_assignment_over_the_time_cap(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    prepare_teacher_letter(coach, owner, lesson(minutes=30))
    track = coach.data(owner)["tracks"][0]
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    clock.advance(days=1)
    coach.apply_changes(owner, track["id"], [{
        "kind": "time_cap", "date": coach.today(owner)["local_date"], "minutes": 10,
        "explicit": True,
    }], "ten-minute-cap")
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    deliveries.tick_owner(owner, clock.now())

    assert len(mail.messages) == 1
    assert "30 minutes" not in mail.messages[0]
    assert coach.deliveries(owner)[-1]["assignment_id"] is None


@pytest.mark.asyncio
async def test_time_cap_regenerates_a_prepared_letter_before_it_is_sent(
    db, clock, owner, monkeypatch
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    first = lesson(minutes=30)
    first["letter"]["body"] = "Give the diagram half an hour."
    prepare_teacher_letter(coach, owner, first)
    track = coach.data(owner)["tracks"][0]
    coach.apply_changes(owner, track["id"], [{
        "kind": "time_cap", "date": coach.today(owner)["local_date"], "minutes": 10,
        "explicit": True,
    }], "ten-minute-cap")

    async def reframe(job, runtime, name, message, *, inputs=None, volatile=""):
        assert inputs["session_minutes"] == 10
        data = lesson("reframe", "Draw one part of the write path", minutes=10)
        data["letter"]["body"] = "Give the first part of the write path ten minutes."
        return SimpleNamespace(data=data)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", reframe)
    deliveries.tick_owner(owner, clock.now())
    assert mail.messages == []
    assert await run_once(coach.jobs, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())

    assert len(mail.messages) == 1
    assert mail.messages[0].startswith("Give the first part")
    assert coach.today(owner)["assignment"]["minutes"] == 10


def test_schedule_selects_only_the_current_message_after_sleep():
    assert schedule_kind(datetime.strptime("07:59", "%H:%M").time(), "08:00", "20:00") is None
    assert schedule_kind(datetime.strptime("08:00", "%H:%M").time(), "08:00", "20:00") == "morning"
    assert schedule_kind(datetime.strptime("20:00", "%H:%M").time(), "08:00", "20:00") == "evening"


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
