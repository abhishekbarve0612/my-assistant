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

from assistant.agent import replay as replay_tool
from assistant.agent.contracts import ModelMessage, ModelRequest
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
from assistant.study_coach.email import (
    StudyEmailService,
    StudyMailRejected,
    StudyMailUnknown,
    study_mail_oauth,
)
from assistant.study_coach.selection import schedule_kind
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.teaching import evening_slot
from assistant.study_coach.traces import StudyTraceStore, recent_runs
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


def prepare_teacher_letter(coach, owner, data, *, occasion="morning", problems=(), send=False):
    today = coach.today(owner)["local_date"]
    track = coach.data(owner)["tracks"][0]
    slot = (
        evening_slot(coach.data(owner), track["id"], today) if occasion == "evening"
        else f"{today}:{occasion}"
    )
    assert coach.save_teacher_letter(
        owner, track["id"], data, revision=track["revision"], slot=slot, occasion=occasion,
        local_date=today, links=[], problems=list(problems), request_id=slot,
    )
    prepared = coach.data(owner)["prepared"][slot]
    if not send:
        return prepared["assignment_id"]
    deliveries_for(coach.db, coach.clock, coach, FakeTelegram())._deliver(
        owner, "telegram", occasion, today, {"track": track, "milestone": None},
        prepared["body"], prepared["subject"], coach.settings(owner),
        assignment_id=prepared["assignment_id"], assignment_draft=prepared["assignment_draft"],
    )
    return coach.data(owner)["deliveries"][-1]["assignment_id"]


CHECKS = (
    "states_the_work", "fits_progress", "follows_preferences",
    "keeps_responsibility", "grounded", "ends_with_follow_up",
)


def verdict(*failed, revision="", wanted_assignment=False):
    return {
        "checks": {name: name not in failed for name in CHECKS},
        "wanted_assignment": wanted_assignment, "revision": revision,
    }


class CoachModel(GatedModel):
    def __init__(self, *calls, brief=None, reviews=(), unrelated=()):
        super().__init__(*calls)
        self.unrelated = set(unrelated)
        self.capabilities = replace(self.capabilities, live=True)
        self.brief = {
            "kind": "assignment", "request": "Send the next study email.", **(brief or {})
        }
        self.reviews = list(reviews)
        self.stages = []
        self.seen = []

    async def stream(self, request):
        stage = request.attribution.get("kind")
        self.stages.append(stage)
        self.seen.append(request)
        if stage == "study_message_filter":
            messages = json.loads(request.system_text("volatile").split("\n", 1)[1])
            kept = [item["id"] for item in messages if item["text"] not in self.unrelated]
            yield text(json.dumps({"study_ids": kept}))
            yield DONE
            return
        if stage in {"study_request_read", "study_note_review"}:
            answer = self.brief if stage == "study_request_read" else (
                self.reviews.pop(0) if self.reviews else verdict()
            )
            yield text(json.dumps(answer))
            yield DONE
            return
        async for event in super().stream(request):
            yield event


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
    model = CoachModel([text(json.dumps(lesson(minutes=20))), DONE])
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
    model = CoachModel([text(json.dumps(extra)), DONE])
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
    second = lesson(title="Trace a cache miss under load", minutes=20)
    second["letter"]["body"] = "Good work tracing that path. Now trace a miss under load."
    teacher = CoachModel([text(json.dumps(first)), DONE], [text(json.dumps(second)), DONE])
    report = {
        "outcome": "done", "reason": "none", "reason_text": "", "requests": [],
        "wants_conversation": False, "summary": "Finished tracing the caching path.",
    }
    reader = CoachModel([text(json.dumps(report)), DONE])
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
    first = prepare_teacher_letter(
        coach, owner, lesson(title="Trace the caching path"), send=True,
    )
    coach.record_report(
        owner, track_id=track["id"], outcome="done", reason="none", reason_text="Diagram drawn.",
        source="app", local_date=today, request_id="finish-first",
    )
    clock.advance(days=1)
    shelved = prepare_teacher_letter(
        coach, owner, lesson(title="Explore cache expiry"), send=True,
    )
    clock.advance(days=1)
    open_work = prepare_teacher_letter(
        coach, owner, lesson("reframe", "Compare eviction policies", set_aside_ids=[shelved]),
        send=True,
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
            send=True,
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
    model = CoachModel([text(json.dumps(lesson(title="Compare LRU and LFU eviction"))), DONE])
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
        if alternative else lesson(title="Write the Two Sum invariant", minutes=10)
    )
    revised["letter"]["body"] = (
        "Try Contains Duplicate and explain your first move."
        if alternative else "Write down the invariant your Two Sum plan relies on."
    )
    if alternative:
        revised["assignment"]["what"] = "Compare a frequency map with a set for membership."
        revised["assignment"]["finish_condition"] = "Explain which one can stop earlier."
    model = CoachModel(*([text(json.dumps(draft)), DONE] for draft in (first, repeated, revised)))
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": model},
    )
    await deliveries.prepare_and_send_now(owner, track_id, "earlier")
    clock.advance(minutes=30)
    new = await deliveries.prepare_and_send_now(owner, track_id, "fresh")

    assert model.dispatches == 3
    assert new["body"].startswith(revised["letter"]["body"])
    assert "leetcode.com/problems/two-sum/" not in new["body"]
    assert new["assignment_id"]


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
    next_note = lesson(title="Compare a frequency map with sorting", minutes=25)
    next_note["letter"]["body"] = "What makes a frequency map a better fit here than sorting?"
    model = CoachModel(*([text(json.dumps(draft)), DONE] for draft in (
        anagram, warmup, repeat, next_note,
    )), reviews=[
        verdict(), verdict(),
        verdict("fits_progress", revision="This repeats the three-minute warm-up."),
    ], unrelated=["A private message unrelated to coaching."])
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
    assert model.stages.count("study_note_review") == 4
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
    telegram = [item for item in context["recent_discussion"] if item["source"] == "telegram"]
    assert [item["text"] for item in telegram] == ["I solved Valid Anagrams with a frequency map."]
    sorting = next(
        json.loads(request.system_text("volatile").split("\n", 1)[1])
        for request in model.seen if request.attribution.get("kind") == "study_message_filter"
    )
    assert "A private message unrelated to coaching." in [item["text"] for item in sorting]
    assert {item["role"] for item in telegram} == {"user"}


async def test_a_plain_telegram_completion_reaches_the_teacher_and_is_not_reassigned(
    db, clock, owner,
):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.apply_changes(owner, track_id, [{
        "kind": "goal", "goal": "Practice DSA problems", "title": "DSA", "explicit": True,
    }], "dsa-goal")
    coach.set_verified_email(owner, "self@example.com")
    work = lesson(title="Valid Anagram", minutes=3, problem_ids=["valid-anagram"])
    prepare_teacher_letter(
        coach, owner, work, problems=[{"id": "valid-anagram", "title": "Valid Anagram"}], send=True,
    )
    bridge = TelegramBridge(
        FakeTelegram(), TelegramLinks(db, clock), make_service(db, clock, GatedModel()),
        WorkspaceService(db, clock), coach,
    )
    message = "I finished Valid Anagrams. I checked mismatched counts in both directions."
    await bridge.handle({"update_id": 401, "message": {
        "chat": {"type": "private", "id": 42}, "text": message,
    }})
    clock.advance(hours=4)
    next_note = lesson(title="Group Anagrams with a counting key", minutes=30)
    next_note["letter"]["body"] = "The count check you made catches a subtle edge case."
    other = lesson(title="Decide when a set is enough", minutes=20)
    other["letter"]["body"] = "When does a set suffice instead of counting?"
    teacher = CoachModel(
        *([text(json.dumps(draft)), DONE] for draft in (next_note, other)),
        brief={"completed_problem_ids": ["valid-anagram"]},
    )
    mail = StudyMailRecorder()
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": teacher},
    )

    await deliveries.prepare_and_send_now(owner, track_id, "first-fresh")
    await deliveries.prepare_and_send_now(owner, track_id, "second-fresh")

    assert teacher.dispatches == 2 and len(mail.messages) == 2
    context = json.loads(teacher.requests[0].system_text("volatile").split("\n", 1)[1])
    (said,) = [item for item in context["recent_discussion"] if item["text"] == message]
    assert (said["role"], said["source"]) == ("user", "telegram") and said["at"]
    assert all(item["id"] != "valid-anagram" for item in context["practice_problems"])
    assert [item["title"] for item in coach.data(owner)["assignments"][1:]] == [
        "Group Anagrams with a counting key", "Decide when a set is enough",
    ]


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
    first = lesson(title="Describe the caching path aloud", minutes=20)
    first["letter"]["body"] = "Try describing the caching path aloud."
    revised = lesson(title="Trace a read on an empty cache", minutes=20)
    revised["letter"]["body"] = "Consider what changes if the cache is empty."
    approve = verdict()
    repeated = verdict("fits_progress", revision="This repeats yesterday's email.")
    teacher = CoachModel(
        [text(json.dumps(first)), DONE], [text(json.dumps(first)), DONE],
        [text(json.dumps(revised if revised_by_model else first)), DONE],
        reviews=[approve, repeated, approve if revised_by_model else repeated],
    )
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": teacher},
    )
    prior = await deliveries.prepare_and_send_now(owner, track_id, "last-night")
    assert prior["state"] == ("unknown" if unknown_send else "sent")
    clock.advance(days=1)
    if not revised_by_model:
        with pytest.raises(DomainError, match="still found a problem"):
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

    class EditingModel(CoachModel):
        async def stream(self, request):
            coach.apply_changes(owner, track_id, [
                {"kind": "tone", "tone": "direct", "explicit": True},
            ], "edit-during-draft")
            async for event in super().stream(request):
                yield event

    teacher = EditingModel([text(json.dumps(lesson(minutes=1))), DONE])
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": teacher},
    )

    result = await deliveries.prepare_and_send_now(owner, track_id, "fresh")
    assert result["state"] == "failed" and "study direction" in result["error"]
    assert mail.messages == []
    assert coach.data(owner)["assignments"] == []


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
    warm_up = lesson(title="Sketch an approach for Binary Search", minutes=15)
    warm_up["letter"] = {
        "subject": "A short warm-up before tomorrow",
        "body": "For an optional warm-up, sketch your first approach to Binary Search.",
    }
    model = CoachModel([text(json.dumps(warm_up)), DONE])
    deliveries = StudyCoachDeliveries(
        db, clock, coach, email, None, "http://localhost", models={"conversation": model},
    )
    note = await deliveries.prepare_and_send_now(owner, None, "prework", discussion_id=discussion)
    assert note["state"] == "sent" and note["track_id"] is None
    context = model.requests[0].system_text("volatile")
    assert "Algorithms course starts tomorrow" in context
    assert "System design prep" not in context


def test_unread_reply_holds_the_morning_note_until_it_is_read(db, clock, owner):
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
    prepare_teacher_letter(coach, owner, lesson("carry_over", "", carry_over_id="a1"))
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    assert telegram.messages == []

    coach.vault.update(owner.owner_id, lambda document: {**document, "pending_replies": []})
    deliveries.tick_owner(owner, clock.now())

    ((_, body),) = telegram.messages
    assert body.startswith("A note.")
    assert coach.deliveries(owner)[0]["assignment_id"] == "a1"
    assert coach.data(owner)["assignments"][0]["issued"] == ["2026-10-21", "2026-10-22"]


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

    async def teach(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
        assert name == "study_teacher" and inputs["needs_assignment"]
        decision = decisions.pop(0)
        sent = ModelRequest([], [ModelMessage.text("user", message)], max_output_tokens=100)
        trace(name, "fake-teacher", sent, {"text": json.dumps(decision)})
        return SimpleNamespace(data=decision)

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
    authorship = coach.deliveries(owner)[-1]["authorship"]
    assert authorship["models"] == {"study_teacher": "fake-teacher"}
    (call,) = StudyTraceStore(db, coach.vault, owner.owner_id).calls(authorship["trace_id"])
    assert json.loads(call["reply"]["text"])["assignment"]["title"] == "Sketch a URL shortener"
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
@pytest.mark.parametrize(("verdicts", "sent"), [
    ([False], "grounded"), ([True, False], "rewritten"), ([True, True], None),
])
async def test_evening_without_a_report_is_checked_for_claims_about_the_day(
    db, clock, owner, monkeypatch, verdicts, sent,
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    prepare_teacher_letter(coach, owner, lesson())
    deliveries.tick_owner(owner, clock.now())
    assignment = coach.deliveries(owner)[-1]["assignment_id"]
    claim = "Nice work today. You finished your exercises."
    drafts = {
        "grounded": "The write path is a useful place to start when you pick this up.",
        "rewritten": "When you pick up the write path, start with the cache miss.",
    }
    pending = [drafts["grounded"]] if verdicts == [False] else [claim, drafts["rewritten"]]
    if sent is None:
        pending = [claim, claim]
    messages, checked = [], []

    async def respond(
        job, runtime, name, message, *, inputs=None, volatile="", name_suffix="", trace=None,
    ):
        if name == "study_evening_grounding":
            checked.append(volatile)
            return SimpleNamespace(data={"unsupported_progress": verdicts[len(checked) - 1]})
        assert json.loads(volatile.split("\n", 1)[1])["evening_check_in"]["report"] is None
        messages.append(message)
        data = lesson("continue", "")
        data["letter"]["body"] = pending[len(messages) - 1]
        return SimpleNamespace(data=data)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", respond)
    clock.advance(hours=10, minutes=30)
    deliveries.tick_owner(owner, clock.now())
    await run_once(coach.jobs, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())

    assert len(checked) == len(verdicts)
    assert all("not reported" not in message for message in messages[:1])
    assert all("has not reported on it" in message for message in messages[1:])
    if sent is None:
        assert len(mail.messages) == 1
        return
    _, body = mail.messages
    assert body.startswith(drafts[sent]) and claim not in body
    assert coach.deliveries(owner)[-1]["assignment_id"] == assignment
    evening = coach.deliveries(owner)[-1]
    coach.vault.update(owner.owner_id, lambda document: (
        document["deliveries"][-1].update(state="failed") or document
    ))
    deliveries.retry(owner, evening["id"], "retry-grounded-letter")
    assert mail.messages[-1] == body


@pytest.mark.asyncio
@pytest.mark.parametrize("arrives", ["while_drafting", "after_drafting"])
async def test_a_report_after_the_evening_draft_gets_a_fresh_evening_note(
    db, clock, owner, monkeypatch, arrives,
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    prepare_teacher_letter(coach, owner, lesson())
    deliveries.tick_owner(owner, clock.now())
    track = coach.data(owner)["tracks"][0]
    seen = []

    def report():
        coach.record_report(
            owner, track_id=track["id"], outcome="done", reason="none",
            reason_text="Drew the whole write path.", source="app",
            local_date=coach.today(owner)["local_date"], request_id="done",
        )

    async def respond(
        job, runtime, name, message, *, inputs=None, volatile="", name_suffix="", trace=None,
    ):
        if name == "study_evening_grounding":
            return SimpleNamespace(data={"unsupported_progress": False})
        context = json.loads(volatile.split("\n", 1)[1])
        seen.append(context["evening_check_in"]["report"])
        if arrives == "while_drafting" and len(seen) == 1:
            report()
        data = lesson("continue", "")
        data["letter"]["body"] = (
            "Which part of the write path surprised you?" if seen[-1]
            else "When you pick up the write path, start with the cache miss."
        )
        return SimpleNamespace(data=data)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", respond)
    clock.advance(hours=10, minutes=30)
    deliveries.tick_owner(owner, clock.now())
    assert await run_once(coach.jobs, HANDLERS, "test-worker")
    if arrives == "after_drafting":
        report()
    deliveries.tick_owner(owner, clock.now())
    assert await run_once(coach.jobs, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    assert len(mail.messages) == 2
    assert mail.messages[-1].startswith("Which part of the write path surprised you?")
    assert seen[0] is None and seen[-1]["outcome"] == "done"


@pytest.mark.asyncio
async def test_evening_teacher_gets_the_actual_report_for_the_delivered_assignment(
    db, clock, owner, monkeypatch,
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    prepare_teacher_letter(coach, owner, lesson())
    deliveries.tick_owner(owner, clock.now())
    assignment = coach.deliveries(owner)[-1]["assignment_id"]
    track = coach.data(owner)["tracks"][0]
    coach.record_report(
        owner, track_id=track["id"], outcome="partial", reason="difficulty",
        reason_text="I drew the write path and got stuck on replication.",
        source="app", local_date=coach.today(owner)["local_date"], request_id="partial",
    )
    body = "Where did the replication question come up in your write path?"

    async def discuss_report(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
        context = json.loads(volatile.split("\n", 1)[1])
        assert context["evening_check_in"] == {
            "assignment_id": assignment,
            "report": {
                "outcome": "partial", "state": "partial", "reason": "difficulty",
                "note": "I drew the write path and got stuck on replication.",
            },
        }
        assert teacher_problems(lesson("new", "Trace a failed replica write", minutes=8), inputs)
        data = lesson("continue", "")
        data["letter"]["body"] = body
        return SimpleNamespace(data=data)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", discuss_report)
    clock.advance(hours=10, minutes=30)
    deliveries.tick_owner(owner, clock.now())
    assert await run_once(coach.jobs, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())

    assert mail.messages[-1].startswith(body)
    assert coach.deliveries(owner)[-1]["assignment_id"] == assignment
    assert [item["state"] for item in coach.data(owner)["assignments"]] == ["partial"]


@pytest.mark.parametrize("older_delivery", [False, True])
def test_late_reply_to_evening_applies_to_the_exercise_in_that_letter(
    db, clock, owner, older_delivery
):
    coach = initialized_coach(db, clock, owner)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    deliveries, _ = email_deliveries(db, clock, coach, owner)
    prepare_teacher_letter(coach, owner, lesson(title="Assignment A"))
    deliveries.tick_owner(owner, clock.now())
    first = coach.deliveries(owner)[-1]["assignment_id"]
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
    prepare_teacher_letter(coach, owner, lesson(title="Assignment B"))
    deliveries.tick_owner(owner, clock.now())
    second = coach.deliveries(owner)[-1]["assignment_id"]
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


def test_reply_to_an_older_evening_preserves_the_morning_milestone(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    email_deliveries(db, clock, coach, owner)
    track = coach.data(owner)["tracks"][0]
    day = coach.today(owner)["local_date"]
    now = clock.now().isoformat()

    def seed(document):
        caching = {"id": "m1", "title": "Review caching"}
        for kind, milestone in (("morning", caching), ("evening", None)):
            document["deliveries"].append({
                "id": kind, "key": f"{day}:email:{kind}", "local_date": day, "channel": "email",
                "kind": kind, "track_id": track["id"], "track_revision": track["revision"],
                "milestone": milestone, "assignment_id": None, "state": "sent",
                "recipient": "self@example.com", "accept_reply": True,
                "subject": "", "body": "", "created_at": now, "updated_at": now,
            })
        return document

    coach.vault.update(owner.owner_id, seed)
    assert coach.add_pending_reply(
        owner, delivery_id="evening", message_id="older-reply", text="I reviewed caching."
    )
    result = coach.apply_reply_reading(owner, "older-reply", {
        "outcome": "done", "reason": "none", "reason_text": "", "requests": [],
    })
    assert result["report"]["milestone_id"] == "m1"


@pytest.mark.asyncio
async def test_delayed_reply_interprets_tomorrow_from_when_the_owner_wrote_it(
    db, clock, owner, monkeypatch,
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    deliveries, _ = email_deliveries(db, clock, coach, owner)
    prepare_teacher_letter(coach, owner, lesson())
    deliveries.tick_owner(owner, clock.now())
    morning = coach.deliveries(owner)[-1]
    sent_at = clock.now() + timedelta(hours=12)
    clock.advance(days=1)
    coach.jobs = JobService(db, clock)
    assert coach.add_pending_reply(
        owner, delivery_id=morning["id"], message_id="delayed-cap",
        text="I only have ten minutes tomorrow.", sent_at=sent_at,
    )

    async def interpret(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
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


def test_retry_of_an_older_ungrounded_evening_note_is_refused(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    deliveries, mail = email_deliveries(db, clock, coach, owner)
    prepare_teacher_letter(coach, owner, lesson())
    deliveries.tick_owner(owner, clock.now())
    clock.advance(hours=10, minutes=30)
    prepare_teacher_letter(coach, owner, lesson("continue", ""), occasion="evening")
    deliveries.tick_owner(owner, clock.now())
    evening = coach.deliveries(owner)[-1]
    assert evening["kind"] == "evening" and len(mail.messages) == 2

    def unsent_old_wording(document):
        document["deliveries"][-1].update(
            state="failed", body="Nice work today. You finished.", subject="You finished today",
        )
        document["deliveries"][-1].pop("grounded_evening", None)
        return document

    coach.vault.update(owner.owner_id, unsent_old_wording)
    with pytest.raises(DomainError, match="cannot be retried"):
        deliveries.retry(owner, evening["id"], "retry-old-evening")
    assert len(mail.messages) == 2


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

    async def respond(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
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

    async def respond(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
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

    async def reframe(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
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
    prepare_teacher_letter(coach, owner, lesson())
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    assert len(telegram.messages) == 1
    assert telegram.messages[0][0] == 42
    assert telegram.messages[0][1].startswith("A note.")
    assert "/study completed" not in telegram.messages[0][1]
    assert coach.deliveries(owner)[0]["state"] == "sent"
    assert coach.today(owner)["assignment"]["title"] == "Sketch a URL shortener"


def test_a_morning_note_that_fails_records_no_assignment(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    prepare_teacher_letter(coach, owner, lesson())
    with db.write() as conn:
        conn.execute("DELETE FROM telegram_links WHERE owner_id = ?", (owner.owner_id,))
    deliveries = deliveries_for(db, clock, coach, FakeTelegram())

    deliveries.tick_owner(owner, clock.now())

    assert coach.deliveries(owner)[0]["state"] == "failed"
    assert coach.data(owner)["assignments"] == []


def test_uncertain_telegram_send_is_not_retried_and_unknown_cannot_be_manual_retry(
    db, clock, owner
):
    coach = initialized_coach(db, clock, owner)
    prepare_teacher_letter(coach, owner, lesson())
    telegram = FakeTelegram(fail=True)
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    records = coach.deliveries(owner)
    assert len(telegram.messages) == 1
    assert len(records) == 1 and records[0]["state"] == "unknown"
    assert records[0]["assignment_id"] == coach.today(owner)["assignment"]["id"]
    with pytest.raises(DomainError, match="unknown send is never retried"):
        deliveries.retry(owner, records[0]["id"], "retry-unknown-1")


def test_a_morning_note_missed_until_evening_is_not_sent_late(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    prepare_teacher_letter(coach, owner, lesson())
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, datetime(2026, 10, 22, 16, 0, tzinfo=UTC))

    assert telegram.messages == []
    assert coach.deliveries(owner) == []
    assert coach.data(owner)["assignments"] == []


def test_quiet_hours_defer_delivery_until_they_end(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)
    clock.advance(hours=12, minutes=30)
    prepare_teacher_letter(coach, owner, lesson("continue", ""), occasion="evening")

    deliveries.tick_owner(owner, clock.now())
    assert telegram.messages == []
    assert coach.deliveries(owner) == []

    clock.advance(hours=9, minutes=30)
    prepare_teacher_letter(coach, owner, lesson())
    deliveries.tick_owner(owner, clock.now())
    assert len(telegram.messages) == 1
    assert coach.deliveries(owner)[0]["kind"] == "morning"


@pytest.mark.asyncio
async def test_daily_silence_starts_one_reset_then_four_weekly_notes(
    db, clock, owner, monkeypatch,
):
    coach = initialized_coach(db, clock, owner)
    monkeypatch.setattr(service_module, "SystemKeyStore", lambda: coach.vault.keys)
    coach.jobs = JobService(db, clock)
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)
    coach.settings(owner, {"availability": dict.fromkeys(
        ("mon", "tue", "wed", "thu", "fri", "sat", "sun"), 40,
    )})
    track = coach.data(owner)["tracks"][0]
    now = clock.now().isoformat()

    def silent_evenings(document):
        for offset in range(10, 0, -1):
            day = (clock.now() - timedelta(days=offset)).date().isoformat()
            document["deliveries"].append({
                "id": f"evening-{offset}", "key": f"{day}:telegram:evening", "local_date": day,
                "channel": "telegram", "kind": "evening", "track_id": track["id"],
                "state": "sent", "body": "", "created_at": now, "updated_at": now,
            })
        return document

    coach.vault.update(owner.owner_id, silent_evenings)
    occasions = []

    async def reconnect(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
        occasions.append(inputs["occasion"])
        data = lesson("continue", "")
        data["letter"]["body"] = f"Checking in ({inputs['occasion']})."
        return SimpleNamespace(data=data)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", reconnect)
    for _ in range(50):
        deliveries.tick_owner(owner, clock.now())
        while await run_once(coach.jobs, HANDLERS, "test-worker"):
            pass
        deliveries.tick_owner(owner, clock.now())
        clock.advance(days=1)

    records = coach.deliveries(owner)
    assert [r["kind"] for r in records] == ["evening"] * 10 + ["reset"] + ["weekly"] * 4
    assert occasions == ["reset"] + ["weekly"] * 4
    assert [message for _, message in telegram.messages][0] == (
        "Checking in (reset).\n\nOpen Study Coach\nhttp://127.0.0.1:8000/study-coach"
    )
    assert coach.data(owner)["tracks"][0]["status"] == "paused"
    assert coach.data(owner)["checkins"] == []


@pytest.mark.asyncio
async def test_a_reset_note_falls_back_to_telegram_when_email_rejects_it(
    db, clock, owner, monkeypatch,
):
    coach = initialized_coach(db, clock, owner)
    coach.settings(owner, {"channels": {"email": True, "telegram": True}})
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()

    def rejected(*args, **kwargs):
        raise StudyMailRejected("Gmail refused the message.")

    monkeypatch.setattr(mail, "send", rejected)
    telegram = FakeTelegram()
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, telegram, "http://127.0.0.1:8000",
    )
    prepare_teacher_letter(coach, owner, lesson("check_in", ""))

    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    email_attempt, telegram_attempt = coach.deliveries(owner)
    assert (email_attempt["channel"], email_attempt["state"]) == ("email", "failed")
    assert (telegram_attempt["channel"], telegram_attempt["state"]) == ("telegram", "sent")
    assert telegram_attempt["kind"] == "reset" and len(telegram.messages) == 1




def teacher_requests(model):
    return [
        json.loads(request.system_text("volatile").split("\n", 1)[1])
        for request in model.seen if request.attribution.get("kind") == "study_teacher"
    ]


def review_contexts(model):
    return [
        json.loads(request.system_text("volatile").split("\n", 1)[1])
        for request in model.seen if request.attribution.get("kind") == "study_note_review"
    ]


async def test_a_draft_the_reviewer_still_rejects_is_held_and_can_be_sent_anyway(
    db, clock, owner,
):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()
    vague = lesson(title="Practice some caching problems", minutes=30)
    vague["letter"]["body"] = "Solve four or five caching problems today."
    still_vague = lesson(title="Practice caching", minutes=30)
    still_vague["letter"]["body"] = "Cover a few caching concepts when you can."
    model = CoachModel(
        [text(json.dumps(vague)), DONE], [text(json.dumps(still_vague)), DONE],
        reviews=[
            verdict("states_the_work", "keeps_responsibility", revision="Name the problems."),
            verdict("states_the_work"),
        ],
    )
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": model},
    )

    with pytest.raises(DomainError) as rejected:
        await deliveries.prepare_and_send_now(owner, track_id, "vague")

    assert rejected.value.code == "output_rejected"
    details = rejected.value.details
    assert details["held_request_id"] == "vague"
    assert details["failed"] == ["Doesn't name the exact work"]
    assert details["body"].startswith(still_vague["letter"]["body"])
    assert mail.messages == []
    assert coach.data(owner)["assignments"] == []
    rewrite = teacher_requests(model)[1]["requested_revision"]
    assert "Name each exercise, concept or task" in rewrite
    assert "Give the work now" in rewrite
    assert rewrite.endswith("Name the problems.")

    sent = await deliveries.send_held(owner, "vague")

    assert sent["state"] == "sent" and sent["kind"] == "on_demand"
    assert mail.messages == [sent["body"]]
    assert sent["body"].startswith(still_vague["letter"]["body"])
    assert sent["authorship"]["sent_despite"] == ["Doesn't name the exact work"]
    assert sent["assignment_id"] == coach.data(owner)["assignments"][0]["id"]
    assert coach.data(owner)["held_note"] is None
    assert await deliveries.send_held(owner, "vague") == sent
    assert len(mail.messages) == 1
    with pytest.raises(DomainError, match="no longer held"):
        await deliveries.send_held(owner, "another")


async def test_a_held_draft_is_refused_after_the_direction_changes(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()
    draft = lesson(title="Practice caching", minutes=30)
    model = CoachModel(
        [text(json.dumps(draft)), DONE], [text(json.dumps(draft)), DONE],
        reviews=[verdict("fits_progress"), verdict("fits_progress")],
    )
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": model},
    )
    with pytest.raises(DomainError, match="still found a problem"):
        await deliveries.prepare_and_send_now(owner, track_id, "held")
    coach.update_track(owner, track_id, {"goal": "Prepare for a database interview"}, "goal")

    with pytest.raises(DomainError, match="direction changed"):
        await deliveries.send_held(owner, "held")

    assert mail.messages == []
    assert coach.data(owner)["held_note"]["request_id"] == "held"


async def test_send_now_is_traced_sealed_and_names_its_models(db, clock, owner, monkeypatch):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()
    draft = lesson(title="Trace a read on an empty cache", minutes=20)
    draft["letter"]["body"] = "Trace one read through an empty cache, step by step."
    model = CoachModel(*([text(json.dumps(draft)), DONE] for _ in range(2)))
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": model},
    )

    sent = await deliveries.prepare_and_send_now(owner, track_id, "traced")

    stages = ["study_request_read", "study_teacher", "study_note_review"]
    assert sent["authorship"] == {
        "trace_id": "send-now:traced", "models": dict.fromkeys(stages, "demo"),
    }
    with db.read() as conn:
        rows = conn.execute(
            "SELECT stage, sealed FROM study_traces WHERE run_id = ? ORDER BY seq",
            ("send-now:traced",),
        ).fetchall()
    assert [row["stage"] for row in rows] == stages
    assert all("empty cache" not in row["sealed"] for row in rows)
    calls = StudyTraceStore(db, coach.vault, owner.owner_id).calls("send-now:traced")
    assert [call["stage"] for call in calls] == stages
    assert json.loads(calls[1]["reply"]["text"]) == draft
    assert "Read the learner's request" in calls[0]["request"].messages[0].plain_text()
    assert recent_runs(db, owner.owner_id)[0]["kind"] == "requested"
    other = GatedModel([text("another model's draft"), DONE])
    monkeypatch.setattr("assistant.agent.replay.Ports.get", lambda self, entry, tier: other)
    monkeypatch.setattr("assistant.agent.catalog.Catalog.unavailable", lambda self, entry: None)
    store = StudyTraceStore(db, coach.vault, owner.owner_id)
    replayed = await replay_tool.replay(
        Settings(), store, "send-now:traced", round_no=1, model_name="ollama:qwen3:8b",
    )
    assert json.loads(replayed["stored"]["text"]) == draft
    assert replayed["replayed"]["text"] == "another model's draft"
    assert other.requests[0].system == calls[1]["request"].system
    assert len(store.calls("send-now:traced")) == 3

    clock.advance(days=31)
    await deliveries.prepare_and_send_now(owner, track_id, "a-month-later")

    with db.read() as conn:
        runs = {row[0] for row in conn.execute("SELECT run_id FROM study_traces")}
    assert runs == {"send-now:a-month-later"}
    coach.destroy(owner)
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM study_traces").fetchone()[0] == 0


async def test_a_note_needs_no_follow_up_and_a_missed_assignment_is_rewritten_as_one(
    db, clock, owner,
):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()
    recap = lesson("continue", "")
    recap["letter"]["body"] = "Here is the recap of cache invalidation you asked for."
    work = lesson(title="Trace two invalidation races", minutes=25)
    model = CoachModel(
        [text(json.dumps(recap)), DONE], [text(json.dumps(recap)), DONE],
        [text(json.dumps(work)), DONE],
        brief={
            "kind": "note", "request": "Recap cache invalidation.", "note_request_ref": "owner-1",
        },
        reviews=[
            verdict("ends_with_follow_up"),
            verdict(wanted_assignment=True, revision="They asked for practice too."),
        ],
    )
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": model},
    )
    coach.save_discussion(
        owner, track_id=track_id, user_text="Send me a recap of cache invalidation.",
        assistant_text="Sure.", wording="model", request_id="ask-recap",
    )

    note = await deliveries.prepare_and_send_now(owner, track_id, "recap")
    assert note["body"].startswith(recap["letter"]["body"])

    clock.advance(minutes=5)
    coach.save_discussion(
        owner, track_id=track_id, user_text="Recap it again and give me practice.",
        assistant_text="Okay.", wording="model", request_id="ask-practice",
    )
    model.brief = {
        "kind": "note", "request": "Recap it and give me practice.", "note_request_ref": "owner-2",
    }
    assigned = await deliveries.prepare_and_send_now(owner, track_id, "practice")

    assert assigned["body"].startswith(work["letter"]["body"])
    rewrite = teacher_requests(model)[-1]
    assert rewrite["requested_brief"]["kind"] == "assignment"
    assert rewrite["requested_revision"] == (
        "Provide the requested assignment in the email. They asked for practice too."
    )
    assert len(mail.messages) == 2


async def test_the_request_reader_sees_the_whole_two_days_and_the_editor_sees_this_weeks_work(
    db, clock, owner,
):
    coach = initialized_coach(db, clock, owner)
    track_id = coach.data(owner)["tracks"][0]["id"]
    coach.set_verified_email(owner, "self@example.com")
    mail = StudyMailRecorder()
    long_report = "I worked through the eviction trade-offs. " * 40
    for index in range(20):
        coach.save_discussion(
            owner, track_id=track_id, user_text=f"Note {index}. {long_report}",
            assistant_text="Thanks.", wording="model", request_id=f"talk-{index}",
        )
    first = lesson(title="Trace a read on an empty cache", minutes=20)
    second = lesson(title="Compare write-through and write-back", minutes=20)
    model = CoachModel([text(json.dumps(first)), DONE], [text(json.dumps(second)), DONE])
    deliveries = StudyCoachDeliveries(
        db, clock, coach, mail, None, "http://localhost", models={"conversation": model},
    )

    await deliveries.prepare_and_send_now(owner, track_id, "first")
    clock.advance(days=1)
    await deliveries.prepare_and_send_now(owner, track_id, "second")

    reading = next(
        json.loads(request.system_text("volatile").split("\n", 1)[1])
        for request in model.seen if request.attribution.get("kind") == "study_request_read"
    )
    learner = [item for item in reading["recent_discussion"] if item["from"] == "learner"]
    assert len(learner) == 20
    assert all(item["text"].endswith(long_report.strip()) for item in learner)
    assert {item["from"] for item in reading["recent_discussion"]} == {"learner", "coach"}
    editor = review_contexts(model)[-1]
    assert [item["title"] for item in editor["recent_work"]] == [first["assignment"]["title"]]
    assert editor["reported_done"] == []
