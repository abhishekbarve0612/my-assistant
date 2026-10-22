"""Web push to the owner's phones (V2 task A4), against a recorded push service."""

import base64
import json
import os
import stat
import zipfile
from datetime import timedelta

import http_ece
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.companion.push import (
    PushChannel,
    PushService,
    WebPushSender,
    load_or_create_keys,
)
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.lifecycle.backup import create_backup
from assistant.reminders.scheduler import ReminderScheduler

HEADERS = {"X-Assistant-Request": "1"}
PHONE = "my-mac.tail1234.ts.net"
PASSPHRASE = "correct horse battery staple"


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class Device:
    """A browser's side of a subscription: its keys can decrypt what it is sent."""

    def __init__(self, endpoint: str) -> None:
        self.endpoint = endpoint
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        raw = self.private_key.public_key().public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint
        )
        self.p256dh = b64(raw)
        self.auth_secret = os.urandom(16)
        self.auth = b64(self.auth_secret)

    def body(self, request_id: str) -> dict:
        return {
            "endpoint": self.endpoint,
            "keys": {"p256dh": self.p256dh, "auth": self.auth},
            "request_id": request_id,
        }

    def decrypt(self, payload: bytes) -> dict:
        plain = http_ece.decrypt(
            payload, private_key=self.private_key, auth_secret=self.auth_secret
        )
        return json.loads(plain)


class RecordedPushService:
    """Stands in for FCM or Apple's push service: records each message and answers with a
    scripted status per endpoint (201 by default)."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.status: dict[str, int | Exception] = {}

    def send(self, subscription, payload, keys, contact) -> int:
        answer = self.status.get(subscription["endpoint"], 201)
        if isinstance(answer, Exception):
            raise answer
        self.sent.append(
            {"endpoint": subscription["endpoint"], "message": json.loads(payload), "sub": contact}
        )
        return answer


@pytest.fixture
def keys(tmp_path):
    return load_or_create_keys(tmp_path / "push" / "vapid.json")


@pytest.fixture
def service_push():
    return RecordedPushService()


@pytest.fixture
def push(db, clock, keys, service_push):
    return PushService(db, clock, keys, service_push, "https://" + PHONE)


ANDROID = "https://fcm.googleapis.com/fcm/send/abc"
IPHONE = "https://web.push.apple.com/QAbc"


def subscribe(push, owner, device: Device, request_id: str):
    return push.subscribe(owner, device.endpoint, device.p256dh, device.auth, request_id)


def test_keys_are_made_once_and_kept_private(tmp_path):
    path = tmp_path / "push" / "vapid.json"
    first = load_or_create_keys(path)
    assert load_or_create_keys(path) == first
    assert len(base64.urlsafe_b64decode(first.public_key + "=")) == 65
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in path.parent.iterdir()] == ["vapid.json"]


def test_subscriptions_are_checked_and_owner_scoped(push, owner, other_owner):
    android = Device(ANDROID)
    subscribe(push, owner, android, "s1")
    subscribe(push, owner, android, "s2")  # subscribing again replaces, never duplicates
    assert push.status(owner)["devices"] == 1
    assert push.status(other_owner)["devices"] == 0
    with pytest.raises(DomainError):
        push.subscribe(owner, "http://insecure.example/x", android.p256dh, android.auth, "s3")
    with pytest.raises(DomainError):
        push.subscribe(owner, IPHONE, "short", android.auth, "s4")
    assert push.unsubscribe(other_owner, ANDROID, "u1") == {"removed": 0}
    assert push.unsubscribe(owner, ANDROID, "u2") == {"removed": 1}
    assert push.status(owner)["devices"] == 0


def test_gone_devices_are_removed_and_failures_counted(db, push, owner, service_push):
    for endpoint, request_id in ((ANDROID, "s1"), (IPHONE, "s2")):
        subscribe(push, owner, Device(endpoint), request_id)
    third = "https://updates.push.services.mozilla.com/wpush/v2/x"
    subscribe(push, owner, Device(third), "s3")
    service_push.status = {IPHONE: 410, third: ConnectionError("unreachable")}
    counts = push.send(owner.owner_id, {"title": "t", "body": "b", "url": "/today"})
    assert counts == {"sent": 1, "removed": 1, "failed": 1}
    with db.read() as conn:
        rows = {
            row["endpoint"]: row
            for row in conn.execute("SELECT * FROM push_subscriptions").fetchall()
        }
    assert set(rows) == {ANDROID, third}
    assert rows[ANDROID]["last_success_at"] is not None
    assert rows[third]["failure_count"] == 1


def test_subscriptions_for_an_old_key_pair_are_dropped(db, clock, tmp_path, owner, push):
    subscribe(push, owner, Device(ANDROID), "s1")
    recorded = RecordedPushService()
    fresh = load_or_create_keys(tmp_path / "other" / "vapid.json")
    replaced = PushService(db, clock, fresh, recorded, "mailto:me@example.com")
    assert replaced.status(owner)["devices"] == 0
    assert replaced.send(owner.owner_id, {"title": "t"}) == {"sent": 0, "removed": 1, "failed": 0}
    assert recorded.sent == []


def test_web_push_sender_encrypts_for_the_device_and_signs_with_vapid(keys):
    device = Device(ANDROID)

    class Response:
        status_code = 201
        text = ""
        headers = {}

    class Session:
        def __init__(self) -> None:
            self.posts = []

        def post(self, url, data=None, headers=None, timeout=None):
            self.posts.append({"url": url, "data": data, "headers": headers})
            return Response()

    session = Session()
    status = WebPushSender(session).send(
        {"endpoint": ANDROID, "keys": {"p256dh": device.p256dh, "auth": device.auth}},
        json.dumps({"title": "Hello"}),
        keys,
        "https://" + PHONE,
    )
    assert status == 201
    [post] = session.posts
    assert post["url"] == ANDROID
    assert post["headers"]["content-encoding"] == "aes128gcm"
    assert post["headers"]["ttl"] == str(24 * 60 * 60)
    assert keys.public_key in post["headers"]["authorization"]
    assert device.decrypt(post["data"]) == {"title": "Hello"}


def action(db, clock, owner, title, *, personal=False):
    """A to-do with a due time; for `personal`, on a personal (Me) goal."""
    coaching = CoachingService(db, clock)
    goal = None
    if personal:
        goal = coaching.create_goal(owner, "workspace-a", "Health", True, f"goal-{title}")["id"]
    made = coaching.create(
        owner,
        "workspace-a",
        ActionDraft(
            kind="todo",
            goal_id=goal,
            title=title,
            reason="",
            minutes=10,
            finish_condition="Done.",
            smaller_version=None,
            origin_message_id=None,
            due_at=clock.now() + timedelta(minutes=1),
        ),
        f"todo-{title}",
    )
    return made


def test_due_reminders_reach_the_phone_and_personal_ones_stay_generic(
    db, clock, owner, push, service_push
):
    subscribe(push, owner, Device(ANDROID), "s1")
    action(db, clock, owner, "Read chapter 3")
    action(db, clock, owner, "Call the doctor", personal=True)
    scheduler = ReminderScheduler(db, clock, channels=[PushChannel(db, push)])
    scheduler.plan(owner, clock.now())
    delivered = scheduler.due(owner, clock.now() + timedelta(minutes=1))
    assert len(delivered) == 2
    messages = [entry["message"] for entry in service_push.sent]
    assert {m["title"] for m in messages} == {"Read chapter 3", "Assistant"}
    generic = next(m for m in messages if m["title"] == "Assistant")
    assert "doctor" not in json.dumps(generic)
    assert all(m["url"] == "/today" for m in messages)
    assert all(entry["sub"] == "https://" + PHONE for entry in service_push.sent)
    refs = scheduler.list(owner)[0].channel_refs
    assert refs["push"]["sent"] == 1


def test_quiet_hours_and_the_daily_cap_hold_back_pushes(db, clock, owner, push, service_push):
    subscribe(push, owner, Device(ANDROID), "s1")
    scheduler = ReminderScheduler(db, clock, channels=[PushChannel(db, push)])
    scheduler.update_settings(owner, {"max_action_reminders": 1}, "cap")
    for title in ("One", "Two"):
        action(db, clock, owner, title)
    scheduler.plan(owner, clock.now())
    scheduler.due(owner, clock.now() + timedelta(minutes=1))
    assert len(service_push.sent) == 1  # the second is held in the app


def settings(tmp_path, **extra) -> Settings:
    return Settings(data_dir=tmp_path, allowed_hosts=["testserver"], **extra)


def test_routes_subscribe_test_and_sign_out_removes_the_device(tmp_path, clock):
    first = create_app(settings(tmp_path), clock=clock)
    first.state.services.identity.initialize(PASSPHRASE)
    app = create_app(settings(tmp_path, phone_host=PHONE), clock=clock)
    recorded = RecordedPushService()
    app.state.services.push.sender = recorded
    laptop_device, phone_device = Device(IPHONE), Device(ANDROID)
    origin = {**HEADERS, "Origin": f"https://{PHONE}"}
    with TestClient(app) as laptop, TestClient(app, base_url=f"https://{PHONE}") as phone:
        status = laptop.get("/api/v1/companion/push").json()
        assert status["devices"] == 0 and len(status["public_key"]) > 80
        made = laptop.post(
            "/api/v1/companion/push-subscriptions",
            json=laptop_device.body("l1"),
            headers=HEADERS,
        )
        assert made.status_code == 200
        assert (
            phone.post(
                "/api/v1/companion/push-subscriptions", json=phone_device.body("p0"), headers=origin
            ).status_code
            == 401
        )
        phone.post("/api/v1/auth/login", json={"passphrase": PASSPHRASE}, headers=origin)
        phone.post(
            "/api/v1/companion/push-subscriptions", json=phone_device.body("p1"), headers=origin
        )
        assert laptop.get("/api/v1/companion/push").json()["devices"] == 2
        sent = phone.post("/api/v1/companion/push-test", json={"request_id": "t1"}, headers=origin)
        assert sent.json() == {"sent": 2, "removed": 0, "failed": 0}
        phone.post("/api/v1/auth/logout", headers=origin)
        assert laptop.get("/api/v1/companion/push").json()["devices"] == 1
        removed = laptop.request(
            "DELETE",
            "/api/v1/companion/push-subscriptions",
            json={"endpoint": IPHONE, "request_id": "l2"},
            headers=HEADERS,
        )
        assert removed.json() == {"removed": 1}
    with zipfile.ZipFile(create_backup(settings(tmp_path))) as archive:
        assert not any("push" in name or "vapid" in name for name in archive.namelist())
