"""The single owner, the passphrase, and login sessions.

On loopback the owner is resolved from the local setup with no passphrase. Any other bind
needs an initialised passphrase (Argon2id) and an opaque session token whose SHA-256 hash is
the only thing stored. Sessions end after 7 idle days or 30 days in total.
"""

import hashlib
import secrets
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from assistant.config import Settings
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

OWNER_ID = "owner"
LOCAL_SESSION_ID = "loopback"
MIN_PASSPHRASE_LENGTH = 12
IDLE_LIMIT = timedelta(days=7)
ABSOLUTE_LIMIT = timedelta(days=30)
MAX_FAILURES = 5
LOCKOUT = timedelta(minutes=15)

_hasher = PasswordHasher()


def _unauthenticated() -> DomainError:
    return DomainError("unauthenticated", "Sign in to continue.")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class IdentityService:
    def __init__(self, db: Database, clock: Clock, settings: Settings) -> None:
        self.db = db
        self.clock = clock
        self.settings = settings
        # Called after a sign-out, for features that keep per-device records.
        self.on_logout: list[Callable[[OwnerContext], None]] = []

    def ensure_local_owner(self) -> str:
        with self.db.write() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO owners (id, display_name, timezone, created_at)"
                " VALUES (?, ?, ?, ?)",
                (OWNER_ID, "Owner", self.settings.timezone, self.clock.now().isoformat()),
            )
        return OWNER_ID

    def is_initialised(self) -> bool:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT 1 FROM owner_credentials WHERE owner_id = ?", (OWNER_ID,)
            ).fetchone()
        return row is not None

    def local_context(self) -> OwnerContext:
        """The owner on loopback. Never used for a non-loopback bind."""
        if not self.settings.is_loopback:
            raise _unauthenticated()
        return OwnerContext(owner_id=OWNER_ID, auth_session_id=LOCAL_SESSION_ID)

    def initialize(self, passphrase: str) -> str:
        """Set (or replace) the owner's passphrase. Replacing it ends every session."""
        if len(passphrase) < MIN_PASSPHRASE_LENGTH:
            raise DomainError(
                "invalid",
                f"Use a passphrase of at least {MIN_PASSPHRASE_LENGTH} characters.",
            )
        owner_id = self.ensure_local_owner()
        digest = _hasher.hash(passphrase)
        now = self.clock.now().isoformat()
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO owner_credentials (owner_id, passphrase_hash, updated_at)"
                " VALUES (?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET"
                " passphrase_hash = excluded.passphrase_hash, updated_at = excluded.updated_at",
                (owner_id, digest, now),
            )
            conn.execute(
                "UPDATE auth_sessions SET revoked_at = ? WHERE owner_id = ? AND revoked_at IS NULL",
                (now, owner_id),
            )
        return owner_id

    def login(self, passphrase: str) -> str:
        now = self.clock.now()
        with self.db.read() as conn:
            failures = conn.execute(
                "SELECT COUNT(*) FROM login_failures WHERE failed_at > ?",
                (stamp(now - LOCKOUT),),
            ).fetchone()[0]
            row = conn.execute(
                "SELECT passphrase_hash FROM owner_credentials WHERE owner_id = ?", (OWNER_ID,)
            ).fetchone()
        if failures >= MAX_FAILURES:
            raise DomainError(
                "too_many_attempts", "Too many failed sign-ins. Try again later.", retryable=True
            )
        if row is None or not self._verify(row["passphrase_hash"], passphrase):
            # Recorded in its own transaction so the failure counts even though we raise.
            with self.db.write() as conn:
                conn.execute("INSERT INTO login_failures (failed_at) VALUES (?)", (stamp(now),))
            raise _unauthenticated()

        token = secrets.token_urlsafe(32)
        with self.db.write() as conn:
            conn.execute("DELETE FROM login_failures")
            conn.execute(
                "INSERT INTO auth_sessions (id, owner_id, token_hash, created_at, last_seen_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, OWNER_ID, _token_hash(token), now.isoformat(), now.isoformat()),
            )
        return token

    def authenticate(self, token: str) -> OwnerContext:
        if not token:
            raise _unauthenticated()
        now = self.clock.now()
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT id, owner_id, created_at, last_seen_at FROM auth_sessions"
                " WHERE token_hash = ? AND revoked_at IS NULL",
                (_token_hash(token),),
            ).fetchone()
            if row is None:
                raise _unauthenticated()
            idle = now - datetime.fromisoformat(row["last_seen_at"])
            age = now - datetime.fromisoformat(row["created_at"])
            if idle > IDLE_LIMIT or age > ABSOLUTE_LIMIT:
                raise _unauthenticated()
            conn.execute(
                "UPDATE auth_sessions SET last_seen_at = ? WHERE id = ?",
                (now.isoformat(), row["id"]),
            )
        return OwnerContext(owner_id=row["owner_id"], auth_session_id=row["id"])

    def logout(self, ctx: OwnerContext) -> None:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE auth_sessions SET revoked_at = ? WHERE id = ? AND owner_id = ?",
                (self.clock.now().isoformat(), ctx.auth_session_id, ctx.owner_id),
            )
        for hook in self.on_logout:
            hook(ctx)

    @staticmethod
    def _verify(stored: str, passphrase: str) -> bool:
        try:
            return _hasher.verify(stored, passphrase)
        except (VerificationError, InvalidHashError):
            return False
