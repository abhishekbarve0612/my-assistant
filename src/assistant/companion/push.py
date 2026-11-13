"""Web Push to the owner's phones (V2 task A4).

Each device that turns notifications on registers a push subscription: an endpoint at its
browser's push service plus the keys that encrypt messages for it. Messages are signed with
this Mac's VAPID key pair, made once in `<data_dir>/push/vapid.json`. Backups copy only the
database and blobs, so the private key never leaves the data folder.

A push service answering 404 or 410 means the device dropped the subscription, so it is
removed. Subscriptions made for an older key pair can never be delivered and are removed
too; the phone subscribes again from Settings.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import sqlite3
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid

from assistant.config import Settings
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.reminders.models import Reminder

log = logging.getLogger(__name__)

GONE = {404, 410}
MAX_ENDPOINT = 2048
# A message waits at the push service for up to a day while the phone is offline.
TTL_SECONDS = 24 * 60 * 60


@dataclass(frozen=True)
class VapidKeys:
    public_key: str  # base64url, uncompressed P-256 point: the browser's applicationServerKey
    private_pem: bytes

    def signer(self) -> Vapid:
        return Vapid.from_pem(self.private_pem)


def load_or_create_keys(path: Path) -> VapidKeys:
    """Read the key pair, making it on first use. Safe when the app and worker race."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        vapid = Vapid()
        vapid.generate_keys()
        raw = vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        record = {"public_key": _b64(raw), "private_pem": vapid.private_pem().decode()}
        fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".vapid-")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as handle:
                json.dump(record, handle)
            os.link(temp, path)  # fails if another process made it first; keep theirs
        except FileExistsError:
            pass
        finally:
            os.unlink(temp)
    record = json.loads(path.read_text())
    return VapidKeys(record["public_key"], record["private_pem"].encode())


class PushSender(Protocol):
    def send(self, subscription: dict, payload: str, keys: VapidKeys, contact: str) -> int:
        """Encrypt and post one message. Returns the push service's HTTP status."""
        ...


class WebPushSender:
    def __init__(self, session=None, timeout: float = 10.0) -> None:
        self.session = session
        self.timeout = timeout

    def send(self, subscription: dict, payload: str, keys: VapidKeys, contact: str) -> int:
        from pywebpush import WebPushException, webpush

        try:
            response = webpush(
                subscription,
                payload,
                vapid_private_key=keys.signer(),
                vapid_claims={"sub": contact},
                ttl=TTL_SECONDS,
                timeout=self.timeout,
                requests_session=self.session,
            )
        except WebPushException as exc:
            if exc.response is None:
                raise
            return exc.response.status_code
        return response.status_code


class PushService:
    def __init__(
        self, db: Database, clock: Clock, keys: VapidKeys, sender: PushSender, contact: str
    ) -> None:
        self.db = db
        self.clock = clock
        self.keys = keys
        self.sender = sender
        self.contact = contact

    def status(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            devices = conn.execute(
                "SELECT COUNT(*) FROM push_subscriptions WHERE owner_id = ?"
                " AND vapid_public_key = ?",
                (ctx.owner_id, self.keys.public_key),
            ).fetchone()[0]
        return {"public_key": self.keys.public_key, "devices": devices}

    def subscribe(
        self, ctx: OwnerContext, endpoint: str, p256dh: str, auth: str, request_id: str
    ) -> dict:
        _check_endpoint(endpoint)
        _check_key(p256dh, "p256dh", 65)
        _check_key(auth, "auth", 16)
        payload = {"endpoint": endpoint, "p256dh": p256dh, "auth": auth}

        def mutation(conn: sqlite3.Connection) -> dict:
            now = stamp(self.clock.now())
            conn.execute(
                "INSERT INTO push_subscriptions (id, owner_id, endpoint, p256dh, auth,"
                " vapid_public_key, auth_session_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(owner_id, endpoint) DO UPDATE SET p256dh = excluded.p256dh,"
                " auth = excluded.auth, vapid_public_key = excluded.vapid_public_key,"
                " auth_session_id = excluded.auth_session_id, failure_count = 0",
                (
                    str(uuid.uuid4()),
                    ctx.owner_id,
                    endpoint,
                    p256dh,
                    auth,
                    self.keys.public_key,
                    ctx.auth_session_id,
                    now,
                ),
            )
            return {"subscribed": True}

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "push.subscribe", payload, mutation, self.clock
            )

    def unsubscribe(self, ctx: OwnerContext, endpoint: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            removed = conn.execute(
                "DELETE FROM push_subscriptions WHERE owner_id = ? AND endpoint = ?",
                (ctx.owner_id, endpoint),
            ).rowcount
            return {"removed": removed}

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "push.unsubscribe",
                {"endpoint": endpoint},
                mutation,
                self.clock,
            )

    def forget_session(self, ctx: OwnerContext) -> None:
        """Signing out stops notifications on the device that signed out."""
        with self.db.write() as conn:
            conn.execute(
                "DELETE FROM push_subscriptions WHERE owner_id = ? AND auth_session_id = ?",
                (ctx.owner_id, ctx.auth_session_id),
            )

    def send(self, owner_id: str, message: dict) -> dict:
        """Send one message to every device of the owner. Never raises for a device."""
        with self.db.write() as conn:
            stale = conn.execute(
                "DELETE FROM push_subscriptions WHERE owner_id = ? AND vapid_public_key != ?",
                (owner_id, self.keys.public_key),
            ).rowcount
            rows = conn.execute(
                "SELECT * FROM push_subscriptions WHERE owner_id = ? ORDER BY created_at, id",
                (owner_id,),
            ).fetchall()
        payload = json.dumps(message)
        counts = {"sent": 0, "removed": stale, "failed": 0}
        for row in rows:
            subscription = {
                "endpoint": row["endpoint"],
                "keys": {"p256dh": row["p256dh"], "auth": row["auth"]},
            }
            try:
                status = self.sender.send(subscription, payload, self.keys, self.contact)
            except Exception:  # noqa: BLE001 - an unreachable push service fails one device
                log.warning("push to %s failed", urlsplit(row["endpoint"]).hostname)
                status = None
            with self.db.write() as conn:
                if status is not None and 200 <= status < 300:
                    counts["sent"] += 1
                    conn.execute(
                        "UPDATE push_subscriptions SET last_success_at = ?, failure_count = 0"
                        " WHERE id = ?",
                        (stamp(self.clock.now()), row["id"]),
                    )
                elif status in GONE:
                    counts["removed"] += 1
                    conn.execute("DELETE FROM push_subscriptions WHERE id = ?", (row["id"],))
                else:
                    counts["failed"] += 1
                    conn.execute(
                        "UPDATE push_subscriptions SET failure_count = failure_count + 1"
                        " WHERE id = ?",
                        (row["id"],),
                    )
        return counts


# What a reminder looks like on the lock screen. Personal (Me) reminders never show their
# text there: anyone holding the phone can read a lock screen.
GENERIC = {"title": "Assistant", "body": "You have a reminder. Open the app to see it."}
BODIES = {
    "action": "Due now. Open Today to start, snooze or skip it.",
    "morning_prompt": "Open Today to plan your day.",
}


class PushChannel:
    """Joins the reminder port. The scheduler applies quiet hours and the daily cap of action
    reminders before any channel delivers, so this channel only sends."""

    name = "push"

    def __init__(self, db: Database, push: PushService) -> None:
        self.db = db
        self.push = push

    def deliver(self, reminder: Reminder) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT owner_id FROM reminders WHERE id = ?", (reminder.id,)
            ).fetchone()
            if row is None:
                return {"sent": 0}
            personal = is_personal(conn, reminder)
        return self.push.send(row["owner_id"], reminder_message(reminder, personal=personal))

    def withdraw(self, reminder: Reminder) -> None:
        return None


def is_personal(conn: sqlite3.Connection, reminder: Reminder) -> bool:
    if reminder.target_kind in {"routine", "weekly_checkin"}:
        return True
    if reminder.target_kind != "action":
        return False
    # A plain to-do shows its title; work for a personal (Me) goal does not.
    row = conn.execute(
        "SELECT COALESCE(g.personal, 0) AS personal FROM actions a"
        " LEFT JOIN goals g ON g.id = a.goal_id WHERE a.id = ?",
        (reminder.target_id,),
    ).fetchone()
    return bool(row and row["personal"])


def reminder_message(reminder: Reminder, *, personal: bool) -> dict:
    url = "/me" if reminder.target_kind in {"routine", "weekly_checkin"} else "/today"
    text = (
        GENERIC
        if personal
        else {
            "title": reminder.title or GENERIC["title"],
            "body": BODIES.get(reminder.target_kind, GENERIC["body"]),
        }
    )
    return {**text, "url": url, "tag": f"reminder-{reminder.id}"}


def build_push(db: Database, clock: Clock, settings: Settings, sender=None) -> PushService:
    keys = load_or_create_keys(settings.data_dir / "push" / "vapid.json")
    return PushService(db, clock, keys, sender or WebPushSender(), push_contact(settings))


def push_contact(settings: Settings) -> str:
    if settings.push_contact:
        return settings.push_contact
    if settings.public_host:
        return f"https://{settings.public_host}"
    return "mailto:assistant@localhost"


def _check_endpoint(endpoint: str) -> None:
    parts = urlsplit(endpoint)
    if len(endpoint) > MAX_ENDPOINT or parts.scheme != "https" or not parts.hostname:
        raise DomainError("invalid", "A push endpoint is an https address.")


def _check_key(value: str, name: str, size: int) -> None:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) != size:
        raise DomainError("invalid", f"The subscription's {name} key is not valid.")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")
