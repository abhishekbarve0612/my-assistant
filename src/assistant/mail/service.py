"""Mail the owner marks for the assistant becomes suggested to-dos (V4 tasks J1-J5).

- Connect: the owner signs in to Google with read-only Gmail and picks one label (default
  "Assistant"). Gmail filters can add the label by themselves.
- Scan: a job lists only that label, skips messages it has seen, reads each new one once,
  and keeps only what it extracted (kind, title, date, amount, the quoted line), the
  message link and when it arrived. Bodies are never stored.
- Suggest: each item waits for the owner. Accepting makes a to-do with that due date, which
  reminders (and the calendar, when connected) pick up. Dismissing drops it.
- Personal: mail items count as Me data. The mentor sees pending ones; tutor and coach
  never do.
- Disconnect: revokes the sign-in and deletes everything extracted. To-dos the owner
  accepted stay unless they ask for those to go too.
"""

from __future__ import annotations

import secrets
import sqlite3
import uuid
from collections.abc import Callable
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from assistant.calendar.port import OAuthPort
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.service import JobService
from assistant.mail.gmail import MailBlocked, MailPort, ReconnectNeeded

DEFAULT_LABEL = "Assistant"
SCAN_JOB = "mail.scan"
MAX_BODY_CHARS = 8_000
DUE_AT = time(9, 0)

PortFactory = Callable[[], MailPort | None]


class MailService:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        *,
        port_factory: PortFactory | None = None,
        oauth: OAuthPort | None = None,
        jobs: JobService | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.port_factory = port_factory
        self.oauth = oauth
        self.jobs = jobs

    # Connection

    def status(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            link = _link(conn, ctx)
            pending = conn.execute(
                "SELECT COUNT(*) FROM mail_items WHERE owner_id = ? AND state = 'suggested'",
                (ctx.owner_id,),
            ).fetchone()[0]
        return {
            "configured": self.oauth is not None,
            "state": link["state"] if link else "disconnected",
            "label": link["label_name"] if link else DEFAULT_LABEL,
            "last_scan_at": link["last_scan_at"] if link else None,
            "suggested": pending,
            # Set when Google refused for a reason only the owner can fix; checks pause
            # until they choose Check now.
            "problem": link["problem"] if link else None,
            "problem_at": link["problem_at"] if link else None,
        }

    def start_connect(self, ctx: OwnerContext, label: str | None = None) -> dict:
        if self.oauth is None:
            raise DomainError(
                "mail_not_configured",
                "Gmail is not set up yet: add the Google OAuth client file first.",
            )
        label = " ".join((label or DEFAULT_LABEL).split())[:100] or DEFAULT_LABEL
        state = secrets.token_urlsafe(24)
        url, verifier = self.oauth.authorization_url(state)
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO mail_links (owner_id, state, label_name, oauth_state, code_verifier,"
                " updated_at) VALUES (?, 'pending', ?, ?, ?, ?) ON CONFLICT(owner_id) DO UPDATE"
                " SET label_name = excluded.label_name, oauth_state = excluded.oauth_state,"
                " code_verifier = excluded.code_verifier, updated_at = excluded.updated_at,"
                " state = CASE WHEN state = 'connected' THEN state ELSE 'pending' END",
                (ctx.owner_id, label, state, verifier, stamp(self.clock.now())),
            )
        return {"auth_url": url}

    def finish_connect(self, ctx: OwnerContext, state: str, code: str) -> dict:
        with self.db.write() as conn:
            row = _link(conn, ctx)
            if (
                row is None
                or not row["oauth_state"]
                or not secrets.compare_digest(row["oauth_state"], state)
            ):
                raise DomainError("forbidden", "This sign-in link is not valid any more.")
            verifier = row["code_verifier"]
            conn.execute(
                "UPDATE mail_links SET oauth_state = NULL, code_verifier = NULL WHERE owner_id = ?",
                (ctx.owner_id,),
            )
        if self.oauth is None:
            raise DomainError("mail_not_configured", "Gmail is not set up yet.")
        self.oauth.exchange(code, verifier)
        with self.db.write() as conn:
            conn.execute(
                "UPDATE mail_links SET state = 'connected', problem = NULL, problem_at = NULL,"
                " updated_at = ? WHERE owner_id = ?",
                (stamp(self.clock.now()), ctx.owner_id),
            )
        return self.status(ctx)

    def set_label(self, ctx: OwnerContext, label: str) -> dict:
        label = " ".join(label.split())[:100]
        if not label:
            raise DomainError("invalid", "Name the Gmail label to read.")
        with self.db.write() as conn:
            if _link(conn, ctx) is None:
                raise DomainError("conflict", "Connect Gmail first.")
            conn.execute(
                "UPDATE mail_links SET label_name = ?, label_id = NULL, updated_at = ?"
                " WHERE owner_id = ?",
                (label, stamp(self.clock.now()), ctx.owner_id),
            )
        return self.status(ctx)

    def disconnect(self, ctx: OwnerContext, keep_todos: bool, request_id: str) -> dict:
        """Revoke the sign-in and delete what was extracted. Accepted to-dos stay when
        `keep_todos`; otherwise they are dropped too."""
        dropped: list[dict] = []
        with self.db.write() as conn:
            if not keep_todos:
                dropped = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT a.id, a.revision FROM mail_items m JOIN actions a"
                        " ON a.id = m.action_id WHERE m.owner_id = ? AND a.state IN"
                        " ('accepted', 'in_progress', 'deferred')",
                        (ctx.owner_id,),
                    )
                ]
            for table in ("mail_items", "mail_seen", "mail_links"):
                conn.execute(f"DELETE FROM {table} WHERE owner_id = ?", (ctx.owner_id,))
        coaching = CoachingService(self.db, self.clock)
        for action in dropped:
            coaching.transition(
                ctx, action["id"], "dropped", action["revision"], f"{request_id}:{action['id']}"
            )
        if self.oauth is not None:
            self.oauth.revoke()
        return self.status(ctx)

    # Suggestions

    def items(self, ctx: OwnerContext, state: str = "suggested") -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM mail_items WHERE owner_id = ? AND state = ?"
                " ORDER BY due_date, created_at",
                (ctx.owner_id, state),
            ).fetchall()
        return [_item(r) for r in rows]

    def accept(self, ctx: OwnerContext, item_id: str, workspace_id: str, request_id: str) -> dict:
        """Make the suggestion a to-do due on its date; reminders take it from there."""
        with self.db.read() as conn:
            row = _row(conn, ctx, item_id)
            owner = conn.execute(
                "SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)
            ).fetchone()
        if row["state"] == "accepted":
            return _item(row)
        if row["state"] != "suggested":
            raise DomainError("conflict", "That suggestion was already dealt with.")
        due = datetime.combine(
            date.fromisoformat(row["due_date"]), DUE_AT, ZoneInfo(owner["timezone"])
        )
        amount = f" ({row['amount']})" if row["amount"] else ""
        action = CoachingService(self.db, self.clock).create(
            ctx,
            workspace_id,
            ActionDraft(
                kind="todo",
                goal_id=None,
                title=f"{row['title']}{amount}"[:200],
                reason=f'From your mail: "{row["quote"]}"'[:500],
                minutes=10,
                finish_condition="Done, or dealt with.",
                smaller_version=None,
                origin_message_id=None,
                due_at=due,
            ),
            request_id,
        )

        def mutation(conn: sqlite3.Connection) -> dict:
            conn.execute(
                "UPDATE mail_items SET state = 'accepted', action_id = ?, updated_at = ?"
                " WHERE id = ? AND owner_id = ?",
                (action["id"], stamp(self.clock.now()), item_id, ctx.owner_id),
            )
            return _item(_row(conn, ctx, item_id))

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, f"{request_id}:mail", "mail.accept", {"id": item_id}, mutation,
                self.clock,
            )  # fmt: skip

    def dismiss(self, ctx: OwnerContext, item_id: str) -> dict:
        with self.db.write() as conn:
            row = _row(conn, ctx, item_id)
            if row["state"] == "suggested":
                conn.execute(
                    "UPDATE mail_items SET state = 'dismissed', updated_at = ? WHERE id = ?",
                    (stamp(self.clock.now()), item_id),
                )
            return _item(_row(conn, ctx, item_id))

    def context_block(self, ctx: OwnerContext) -> str:
        """Pending suggestions, for the mentor only (they are personal)."""
        pending = self.items(ctx)[:5]
        if not pending:
            return ""
        lines = [f"- {p['title']}, by {p['due_date']}" for p in pending]
        return "From the owner's mail, waiting for their yes:\n" + "\n".join(lines)

    # Scanning

    def queue_scan(self, ctx: OwnerContext, key: str, *, retry: bool = False) -> None:
        """Queue a check. Hourly checks skip a connection with a standing problem; the
        owner's Check now (`retry`) clears it and tries again."""
        if self.jobs is None:
            return
        with self.db.read() as conn:
            link = _link(conn, ctx)
        if link is None or link["state"] != "connected":
            return
        if link["problem"] and not retry:
            return
        self.jobs.enqueue(ctx, None, SCAN_JOB, {}, f"mail-scan:{key}")

    def new_messages(self, ctx: OwnerContext) -> tuple[MailPort, list[str]] | None:
        """The port and the unseen message IDs under the owner's label, or None when mail
        is not connected. Marks the link for reconnect when the sign-in has lapsed."""
        with self.db.read() as conn:
            link = _link(conn, ctx)
        if link is None or link["state"] != "connected" or self.port_factory is None:
            return None
        try:
            port = self.port_factory()
            if port is None:
                return None
            label_id = link["label_id"] or self._resolve_label(ctx, port, link["label_name"])
            if label_id is None:
                return port, []
            ids = port.list_ids(label_id)
        except MailBlocked as exc:
            with self.db.write() as conn:
                conn.execute(
                    "UPDATE mail_links SET problem = ?, problem_at = ? WHERE owner_id = ?",
                    (exc.message, stamp(self.clock.now()), ctx.owner_id),
                )
            return None
        except ReconnectNeeded:
            with self.db.write() as conn:
                conn.execute(
                    "UPDATE mail_links SET state = 'needs_reconnect' WHERE owner_id = ?",
                    (ctx.owner_id,),
                )
            return None
        if link["problem"]:
            with self.db.write() as conn:
                conn.execute(
                    "UPDATE mail_links SET problem = NULL, problem_at = NULL WHERE owner_id = ?",
                    (ctx.owner_id,),
                )
        with self.db.read() as conn:
            seen = {
                r["message_id"]
                for r in conn.execute(
                    "SELECT message_id FROM mail_seen WHERE owner_id = ?", (ctx.owner_id,)
                )
            }
        return port, [i for i in ids if i not in seen]

    def label_id(self, ctx: OwnerContext) -> str | None:
        with self.db.read() as conn:
            link = _link(conn, ctx)
        return link["label_id"] if link else None

    def _resolve_label(self, ctx: OwnerContext, port: MailPort, name: str) -> str | None:
        found = next((lb["id"] for lb in port.labels() if lb["name"] == name), None)
        if found is not None:
            with self.db.write() as conn:
                conn.execute(
                    "UPDATE mail_links SET label_id = ? WHERE owner_id = ?",
                    (found, ctx.owner_id),
                )
        return found

    def record(self, ctx: OwnerContext, message, items: list[dict]) -> None:
        """Keep what was extracted from one message, and mark it seen. Never the body."""
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO mail_seen (owner_id, message_id, seen_at) VALUES (?, ?, ?)",
                (ctx.owner_id, message.id, now),
            )
            for item in items:
                conn.execute(
                    "INSERT INTO mail_items (id, owner_id, message_id, link, received_at, kind,"
                    " title, due_date, amount, quote, state, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'suggested', ?, ?)",
                    (uuid.uuid4().hex, ctx.owner_id, message.id, message.link,
                     stamp(message.received_at), item["kind"], item["title"], item["due_date"],
                     item["amount"], item["quote"], now, now),
                )  # fmt: skip
            conn.execute(
                "UPDATE mail_links SET last_scan_at = ? WHERE owner_id = ?", (now, ctx.owner_id)
            )


def _link(conn: sqlite3.Connection, ctx: OwnerContext) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM mail_links WHERE owner_id = ?", (ctx.owner_id,)).fetchone()


def _row(conn: sqlite3.Connection, ctx: OwnerContext, item_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM mail_items WHERE id = ? AND owner_id = ?", (item_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That suggestion was not found.")
    return row


def _item(row: sqlite3.Row) -> dict:
    return {
        k: row[k]
        for k in (
            "id", "kind", "title", "due_date", "amount", "quote", "link", "received_at",
            "state", "action_id",
        )
    }  # fmt: skip


def build_mail(db: Database, clock: Clock, settings, jobs: JobService | None = None) -> MailService:
    """The mail service, with Gmail wired in when an OAuth client file is configured."""
    from assistant.mail.gmail import gmail_oauth, google_mail_factory

    if settings.google_client_secrets_file is None:
        return MailService(db, clock, jobs=jobs)
    oauth = gmail_oauth(
        settings.google_client_secrets_file, settings.google_mail_redirect_uri, settings.data_dir
    )
    return MailService(db, clock, port_factory=google_mail_factory(oauth), oauth=oauth, jobs=jobs)
