"""The IDE link: an editor's view of one practice folder, read by the tutor and interviewer.

An editor is paired once (a one-time code from Settings, exchanged for a key the editor keeps
in its secure storage; only a hash is stored here). In the editor, the owner links one folder
to a practice session: a workshop, a DSA session, an interview or a chat thread. From then on
the extension sends the folder's file list, the text of files as they're saved (and the file
he is in after a short idle), the editor's errors and warnings, and a small activity summary
each minute. Nothing is sent for a folder he hasn't linked, while a link is paused, or for
paths `files.excluded` refuses. Editors without the extension get the same through a watched
folder (watch.py), from saved files only.

The assistant only reads: the context block and the read-only tools (tools.py) show it the
files, and checks go through the reviews that already exist (actions.py). Nothing here can
change a file in his folder.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta

from assistant.continuity.scope import clean_text, not_found
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.ide import files as F

MAX_DEVICES = 10
PAIR_MINUTES = 10
PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I to misread
MAX_REVISIONS = 20
MAX_PROBLEMS = 50
MAX_NOTES = 30
TARGETS = ("workshop", "dsa", "interview", "thread")
VIEWS = ("shared", "at_end")
SEVERITIES = ("error", "warning", "info", "hint")
# Stuck signals the extension may report (see extension/ide README); the app decides.
SIGNALS = ("idle", "same_error", "churn")
OFFER_MINUTES = 10  # an offer stays open this long, and the next waits at least this long
BACKOFF_MINUTES = 30  # after two ignored offers in a row
INTERVIEW_KINDS_SHARED = ("lld",)  # rounds the interviewer watches as you go by default
CONTEXT_FILES = 60
CONTEXT_EXCERPT = 3_000


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _refused() -> DomainError:
    return DomainError("unauthenticated", "This editor was unpaired. Pair it again from Settings.")


def _now(clock: Clock) -> str:
    return stamp(clock.now())


class IdeService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    # Pairing, from Settings (a signed-in session) and then from the editor (a code)

    def pair_code(self, ctx: OwnerContext, name: str) -> dict:
        name = " ".join(str(name).split())[:100] or "My editor"
        code = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(8))
        now = self.clock.now()
        expires = stamp(now + timedelta(minutes=PAIR_MINUTES))
        with self.db.write() as conn:
            live = conn.execute(
                "SELECT COUNT(*) FROM ide_devices WHERE owner_id = ? AND revoked_at IS NULL"
                " AND (token_hash IS NOT NULL OR pair_expires_at > ?)",
                (ctx.owner_id, stamp(now)),
            ).fetchone()[0]
            if live >= MAX_DEVICES:
                raise DomainError("conflict", f"Unpair an editor first (at most {MAX_DEVICES}).")
            device_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO ide_devices (id, owner_id, name, pair_hash, pair_expires_at,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (device_id, ctx.owner_id, name, _hash(code), expires, stamp(now)),
            )
        # Shown once, for him to type into the editor.
        return {
            "id": device_id,
            "name": name,
            "code": f"{code[:4]}-{code[4:]}",
            "expires_at": expires,
        }

    def pair(self, code: str, editor: str = "") -> dict:
        """The editor trades the one-time code for its key. The key is returned only here."""
        code = "".join(ch for ch in str(code).upper() if ch.isalnum())
        token = secrets.token_urlsafe(32)
        now = _now(self.clock)
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT id, owner_id, name FROM ide_devices WHERE pair_hash = ?"
                " AND revoked_at IS NULL AND token_hash IS NULL AND pair_expires_at > ?",
                (_hash(code), now),
            ).fetchone()
            if row is None:
                raise DomainError(
                    "unauthenticated",
                    "That code is wrong or has expired. Get a new one in Settings.",
                )
            conn.execute(
                "UPDATE ide_devices SET token_hash = ?, pair_hash = NULL, pair_expires_at = NULL,"
                " paired_at = ?, last_used_at = ?, editor = ? WHERE id = ?",
                (_hash(token), now, now, " ".join(str(editor).split())[:60], row["id"]),
            )
        return {"device_id": row["id"], "name": row["name"], "token": token}

    def devices(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT id, name, editor, created_at, paired_at, last_used_at FROM ide_devices"
                " WHERE owner_id = ? AND revoked_at IS NULL AND token_hash IS NOT NULL"
                " ORDER BY created_at",
                (ctx.owner_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def revoke(self, ctx: OwnerContext, device_id: str) -> dict:
        now = _now(self.clock)
        with self.db.write() as conn:
            changed = conn.execute(
                "UPDATE ide_devices SET revoked_at = ? WHERE id = ? AND owner_id = ?"
                " AND revoked_at IS NULL",
                (now, device_id, ctx.owner_id),
            ).rowcount
            if not changed:
                raise not_found("editor")
            # Its folders stop being read at once; he can link them again from a new pairing.
            conn.execute(
                "UPDATE ide_links SET state = 'paused', updated_at = ? WHERE device_id = ?"
                " AND state = 'linked'",
                (now, device_id),
            )
        return {"revoked": device_id}

    def authenticate(self, header: str | None) -> tuple[OwnerContext, str]:
        scheme, _, token = (header or "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise _refused()
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT id, owner_id FROM ide_devices WHERE token_hash = ? AND revoked_at IS NULL",
                (_hash(token.strip()),),
            ).fetchone()
            if row is None:
                raise _refused()
            conn.execute(
                "UPDATE ide_devices SET last_used_at = ? WHERE id = ?",
                (_now(self.clock), row["id"]),
            )
        ctx = OwnerContext(owner_id=row["owner_id"], auth_session_id=f"ide:{row['id']}")
        return ctx, row["id"]

    # Settings

    def settings(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM ide_settings WHERE owner_id = ?", (ctx.owner_id,)
            ).fetchone()
        if row is None:
            return {
                "nudges": True, "stuck_minutes": 5, "hourly_cap": 3, "excludes": [],
                "keep_days": 30,
            }  # fmt: skip
        return {
            "nudges": bool(row["nudges"]),
            "stuck_minutes": row["stuck_minutes"],
            "hourly_cap": row["hourly_cap"],
            "excludes": json.loads(row["excludes_json"]),
            "keep_days": row["keep_days"],
        }

    def update_settings(self, ctx: OwnerContext, changes: dict) -> dict:
        current = {**self.settings(ctx), **{k: v for k, v in changes.items() if v is not None}}
        bounds = {"stuck_minutes": (2, 30), "hourly_cap": (1, 6), "keep_days": (0, 365)}
        for key, (low, high) in bounds.items():
            value = current[key]
            if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                raise DomainError("invalid", f"{key} must be a whole number from {low} to {high}.")
        excludes = F.clean_excludes(current["excludes"])
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO ide_settings (owner_id, nudges, stuck_minutes, hourly_cap,"
                " excludes_json, keep_days, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(owner_id) DO UPDATE SET nudges = excluded.nudges,"
                " stuck_minutes = excluded.stuck_minutes, hourly_cap = excluded.hourly_cap,"
                " excludes_json = excluded.excludes_json, keep_days = excluded.keep_days,"
                " updated_at = excluded.updated_at",
                (
                    ctx.owner_id, int(bool(current["nudges"])), current["stuck_minutes"],
                    current["hourly_cap"], json.dumps(excludes), current["keep_days"],
                    _now(self.clock),
                ),
            )  # fmt: skip
        return self.settings(ctx)

    # What can be linked

    def targets(self, ctx: OwnerContext) -> list[dict]:
        """Sessions a folder can be linked to, newest first, for the editor's picker."""
        with self.db.read() as conn:
            items = [
                {"kind": "workshop", "id": r["id"], "title": f"Workshop: {r['title']}",
                 "workspace_id": r["workspace_id"]}
                for r in conn.execute(
                    "SELECT id, title, workspace_id FROM workshops WHERE owner_id = ?"
                    " AND state = 'active' ORDER BY updated_at DESC LIMIT 20",
                    (ctx.owner_id,),
                )
            ]  # fmt: skip
            items += [
                {"kind": "dsa", "id": r["id"], "title": r["title"],
                 "workspace_id": r["workspace_id"]}
                for r in conn.execute(
                    "SELECT s.id, s.workspace_id, t.title FROM dsa_sessions s"
                    " JOIN threads t ON t.id = s.thread_id WHERE s.owner_id = ?"
                    " AND s.state = 'active' AND s.mode = 'tutor'"
                    " ORDER BY s.created_at DESC LIMIT 20",
                    (ctx.owner_id,),
                )
            ]  # fmt: skip
            items += [
                {"kind": "interview", "id": r["id"], "title": f"Interview: {r['title']}",
                 "workspace_id": r["workspace_id"]}
                for r in conn.execute(
                    "SELECT s.id, s.workspace_id, t.title FROM interview_sessions s"
                    " JOIN threads t ON t.id = s.thread_id WHERE s.owner_id = ?"
                    " AND s.state IN ('running', 'paused') ORDER BY s.created_at DESC LIMIT 20",
                    (ctx.owner_id,),
                )
            ]  # fmt: skip
            items += [
                {"kind": "thread", "id": r["id"], "title": r["title"],
                 "workspace_id": r["workspace_id"]}
                for r in conn.execute(
                    "SELECT t.id, t.title, t.workspace_id FROM threads t"
                    " JOIN workspaces w ON w.id = t.workspace_id"
                    " WHERE t.owner_id = ? AND w.personal = 0 AND w.archived_at IS NULL"
                    " AND t.role IN ('study', 'tutor', 'coach', 'thinking_partner')"
                    " ORDER BY COALESCE((SELECT MAX(created_at) FROM messages m"
                    " WHERE m.thread_id = t.id), t.created_at) DESC LIMIT 15",
                    (ctx.owner_id,),
                )
            ]  # fmt: skip
        return items

    # Links

    def link(
        self,
        ctx: OwnerContext,
        request_id: str,
        *,
        target_kind: str,
        target_id: str,
        label: str,
        device_id: str | None = None,
        mode: str = "extension",
        root_path: str | None = None,
        view: str | None = None,
        excludes: list[str] | None = None,
    ) -> dict:
        """Link a folder to a session. Linking the same session again (a reload, another
        window) picks the existing link back up instead of starting over."""
        if target_kind not in TARGETS:
            raise DomainError("invalid", f"Link to one of: {', '.join(TARGETS)}.")
        if view is not None and view not in VIEWS:
            raise DomainError("invalid", "The interviewer's view is shared or at_end.")
        label = clean_text(label, "The folder name", 200)
        excludes = F.clean_excludes(excludes)

        def mutation(conn: sqlite3.Connection) -> dict:
            workspace_id, thread_id, default_view = self._resolve(conn, ctx, target_kind, target_id)
            now = _now(self.clock)
            existing = conn.execute(
                "SELECT id FROM ide_links WHERE owner_id = ? AND target_kind = ? AND target_id = ?"
                " AND mode = ? AND state != 'ended' ORDER BY created_at DESC LIMIT 1",
                (ctx.owner_id, target_kind, target_id, mode),
            ).fetchone()
            if existing is not None:
                conn.execute(
                    "UPDATE ide_links SET device_id = COALESCE(?, device_id), label = ?,"
                    " excludes_json = ?, state = 'linked', updated_at = ? WHERE id = ?",
                    (device_id, label, json.dumps(excludes), now, existing["id"]),
                )
                self._event(conn, ctx, existing["id"], "relinked", {})
                return {"id": existing["id"]}
            chosen = view or default_view
            link_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO ide_links (id, owner_id, device_id, workspace_id, thread_id, label,"
                " mode, root_path, target_kind, target_id, view, revealed, state, excludes_json,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'linked',"
                " ?, ?, ?)",
                (
                    link_id, ctx.owner_id, device_id, workspace_id, thread_id, label, mode,
                    root_path, target_kind, target_id, chosen, int(chosen == "shared"),
                    json.dumps(excludes), now, now,
                ),
            )  # fmt: skip
            self._event(conn, ctx, link_id, "linked", {"target": target_kind, "view": chosen})
            return {"id": link_id}

        payload = {"kind": target_kind, "id": target_id, "label": label, "mode": mode}
        with self.db.write() as conn:
            made = apply_once(conn, ctx, request_id, "ide.link", payload, mutation, self.clock)
        return self.get(ctx, made["id"])

    def _resolve(
        self, conn: sqlite3.Connection, ctx: OwnerContext, kind: str, target_id: str
    ) -> tuple[str, str, str]:
        """(workspace, thread, default interviewer view) for a target he owns and can link."""
        if kind == "workshop":
            row = conn.execute(
                "SELECT id, workspace_id, title, state FROM workshops"
                " WHERE id = ? AND owner_id = ?",
                (target_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("workshop")
            if row["state"] != "active":
                raise DomainError("conflict", "Link a workshop that is under way.")
            # A workshop has no chat of its own; the editor's side panel talks in this one.
            earlier = conn.execute(
                "SELECT thread_id FROM ide_links WHERE target_kind = 'workshop' AND target_id = ?"
                " AND thread_id IS NOT NULL ORDER BY created_at DESC LIMIT 1",
                (target_id,),
            ).fetchone()
            if earlier is not None:
                return row["workspace_id"], earlier["thread_id"], "shared"
            thread_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
                " VALUES (?, ?, ?, ?, 'tutor', ?)",
                (
                    thread_id, ctx.owner_id, row["workspace_id"],
                    f"Workshop: {row['title']}"[:200], _now(self.clock),
                ),
            )  # fmt: skip
            return row["workspace_id"], thread_id, "shared"
        if kind == "dsa":
            row = conn.execute(
                "SELECT workspace_id, thread_id, state FROM dsa_sessions WHERE id = ?"
                " AND owner_id = ?",
                (target_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("practice session")
            if row["state"] != "active":
                raise DomainError("conflict", "That practice session has ended.")
            return row["workspace_id"], row["thread_id"], "shared"
        if kind == "interview":
            row = conn.execute(
                "SELECT workspace_id, thread_id, state, kind FROM interview_sessions"
                " WHERE id = ? AND owner_id = ?",
                (target_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("interview")
            if row["state"] not in ("running", "paused"):
                raise DomainError("conflict", "That interview has ended.")
            view = "shared" if row["kind"] in INTERVIEW_KINDS_SHARED else "at_end"
            return row["workspace_id"], row["thread_id"], view
        row = conn.execute(
            "SELECT t.workspace_id, t.role, w.personal FROM threads t"
            " JOIN workspaces w ON w.id = t.workspace_id WHERE t.id = ? AND t.owner_id = ?",
            (target_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("thread")
        if row["personal"] or row["role"] in ("mentor", "interviewer", "dsa_tutor"):
            raise DomainError(
                "invalid",
                "Link a study chat. Interviews and DSA sessions are linked as themselves.",
            )
        return row["workspace_id"], target_id, "shared"

    def set_state(
        self, ctx: OwnerContext, link_id: str, state: str, device_id: str | None = None
    ) -> dict:
        if state not in ("linked", "paused", "ended"):
            raise DomainError("invalid", "A link is linked, paused or ended.")
        with self.db.write() as conn:
            row = self._link(conn, ctx, link_id, device_id)
            if row["state"] == "ended":
                raise DomainError("conflict", "This link has ended. Link the folder again.")
            now = _now(self.clock)
            conn.execute(
                "UPDATE ide_links SET state = ?, updated_at = ?, ended_at = ? WHERE id = ?",
                (state, now, now if state == "ended" else None, link_id),
            )
            self._event(conn, ctx, link_id, state, {})
        return self.get(ctx, link_id)

    def get(self, ctx: OwnerContext, link_id: str, device_id: str | None = None) -> dict:
        with self.db.read() as conn:
            return link_json(conn, self._link(conn, ctx, link_id, device_id))

    def links(self, ctx: OwnerContext, live_only: bool = False) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM ide_links WHERE owner_id = ?"
                + (" AND state != 'ended'" if live_only else "")
                + " ORDER BY updated_at DESC LIMIT 50",
                (ctx.owner_id,),
            ).fetchall()
            return [link_json(conn, row) for row in rows]

    def for_target(self, ctx: OwnerContext, kind: str, target_id: str) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM ide_links WHERE owner_id = ? AND target_kind = ? AND target_id = ?"
                " AND state != 'ended' ORDER BY created_at DESC LIMIT 1",
                (ctx.owner_id, kind, target_id),
            ).fetchone()
            return link_json(conn, row) if row else None

    def for_thread(self, ctx: OwnerContext, thread_id: str | None) -> sqlite3.Row | None:
        if not thread_id:
            return None
        with self.db.read() as conn:
            return conn.execute(
                "SELECT * FROM ide_links WHERE owner_id = ? AND thread_id = ? AND state = 'linked'"
                " ORDER BY updated_at DESC LIMIT 1",
                (ctx.owner_id, thread_id),
            ).fetchone()

    def linked(self, ctx: OwnerContext, thread_id: str | None) -> bool:
        """Whether this thread can read an editor folder now (an interview kept until the end
        counts only once he has said he's done)."""
        row = self.for_thread(ctx, thread_id)
        return row is not None and bool(row["revealed"])

    def _link(
        self, conn: sqlite3.Connection, ctx: OwnerContext, link_id: str, device_id: str | None
    ) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM ide_links WHERE id = ? AND owner_id = ?", (link_id, ctx.owner_id)
        ).fetchone()
        if row is None:
            raise not_found("linked folder")
        # An editor reaches only the links it made (or watched folders it was given).
        if device_id is not None and row["device_id"] not in (None, device_id):
            raise not_found("linked folder")
        return row

    def _event(
        self, conn: sqlite3.Connection, ctx: OwnerContext, link_id: str, kind: str, data: dict
    ) -> None:
        conn.execute(
            "INSERT INTO ide_events (id, owner_id, link_id, kind, data_json, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, ctx.owner_id, link_id, kind, json.dumps(data), _now(self.clock)),
        )

    # What the editor sends

    def sync(
        self,
        ctx: OwnerContext,
        link_id: str,
        *,
        device_id: str | None = None,
        files: list[dict] | None = None,
        removed: list[str] | None = None,
        tree: list[str] | None = None,
        active: dict | None = None,
        problems: list[dict] | None = None,
    ) -> dict:
        """Store what changed. Unchanged files cost nothing; refused paths are reported back,
        never stored."""
        settings = self.settings(ctx)
        now = _now(self.clock)
        stored, skipped = [], []
        with self.db.write() as conn:
            row = self._link(conn, ctx, link_id, device_id)
            if row["state"] != "linked":
                return {"state": row["state"], "stored": [], "skipped": []}
            extra = settings["excludes"] + json.loads(row["excludes_json"])
            live = {
                r["path"]: r
                for r in conn.execute(
                    "SELECT f.path, f.content_hash, f.revision, f.deleted FROM ide_files f"
                    " WHERE f.link_id = ? AND f.revision = (SELECT MAX(revision) FROM ide_files"
                    " WHERE link_id = f.link_id AND path = f.path)",
                    (link_id,),
                )
            }
            count = sum(1 for r in live.values() if not r["deleted"])
            for item in files or []:
                path, text = item.get("path"), item.get("text")
                try:
                    path = F.clean_path(path)
                except DomainError:
                    skipped.append({"path": str(path)[:200], "reason": "outside"})
                    continue
                if F.excluded(path, extra):
                    skipped.append({"path": path, "reason": "excluded"})
                    continue
                if not isinstance(text, str):
                    skipped.append({"path": path, "reason": "not_text"})
                    continue
                data = text.encode("utf-8", "replace")
                if len(data) > F.MAX_FILE_BYTES:
                    skipped.append({"path": path, "reason": "too_large"})
                    continue
                digest = hashlib.sha256(data).hexdigest()
                before = live.get(path)
                if (
                    before is not None
                    and not before["deleted"]
                    and before["content_hash"] == digest
                ):
                    continue
                if (before is None or before["deleted"]) and count >= F.MAX_FILES:
                    skipped.append({"path": path, "reason": "too_many_files"})
                    continue
                revision = (before["revision"] + 1) if before is not None else 1
                if before is None and row["last_sync_at"] is not None:
                    # A file made after linking starts empty, so "since linked" shows all of it.
                    conn.execute(
                        "INSERT INTO ide_files (link_id, path, revision, content, content_hash,"
                        " size, created_at) VALUES (?, ?, 1, ?, ?, 0, ?)",
                        (link_id, path, F.pack(""), hashlib.sha256(b"").hexdigest(), now),
                    )
                    revision = 2
                conn.execute(
                    "INSERT INTO ide_files (link_id, path, revision, content, content_hash, size,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (link_id, path, revision, F.pack(text), digest, len(data), now),
                )
                _trim(conn, link_id, path, revision)
                if before is None or before["deleted"]:
                    count += 1
                stored.append(path)
            for path in removed or []:
                try:
                    path = F.clean_path(path)
                except DomainError:
                    continue
                before = live.get(path)
                if before is None or before["deleted"]:
                    continue
                conn.execute(
                    "INSERT INTO ide_files (link_id, path, revision, content, content_hash, size,"
                    " deleted, created_at) VALUES (?, ?, ?, NULL, '', 0, 1, ?)",
                    (link_id, path, before["revision"] + 1, now),
                )
            updates = {"last_sync_at": now, "updated_at": now}
            if tree is not None:
                # Names only, for files the extension doesn't send (yet): an empty file he just
                # created still ticks off "create this file".
                for path in tree[: F.MAX_FILES]:
                    try:
                        path = F.clean_path(path)
                    except DomainError:
                        continue
                    if path not in live and path not in stored and not F.excluded(path, extra):
                        conn.execute(
                            "INSERT OR IGNORE INTO ide_files (link_id, path, revision, content,"
                            " content_hash, size, created_at) VALUES (?, ?, 1, ?, ?, 0, ?)",
                            (link_id, path, F.pack(""), hashlib.sha256(b"").hexdigest(), now),
                        )
            if active is not None:
                try:
                    updates["active_path"] = F.clean_path(active.get("path"))
                    line = active.get("line")
                    updates["active_line"] = int(line) if isinstance(line, int) else None
                except DomainError:
                    pass
            if problems is not None:
                updates["problems_json"] = json.dumps(_clean_problems(problems, extra))
            assignments = ", ".join(f"{key} = ?" for key in updates)
            conn.execute(
                f"UPDATE ide_links SET {assignments} WHERE id = ?", (*updates.values(), link_id)
            )
            if stored:
                self._event(conn, ctx, link_id, "sync", {"files": stored[:50]})
        return {"state": "linked", "stored": stored, "skipped": skipped}

    # Reading the folder back (for the context block, tools, checks and the web app)

    def tree(self, conn: sqlite3.Connection, link_id: str) -> list[dict]:
        rows = conn.execute(
            "SELECT f.path, f.size, f.revision, f.created_at FROM ide_files f WHERE f.link_id = ?"
            " AND f.deleted = 0 AND f.revision = (SELECT MAX(revision) FROM ide_files"
            " WHERE link_id = f.link_id AND path = f.path) ORDER BY f.path",
            (link_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def text(
        self, conn: sqlite3.Connection, link_id: str, path: str, revision: int | None = None
    ) -> tuple[str, int] | None:
        """A file's text and revision (the latest unless one is named), or None."""
        path = F.clean_path(path)
        if revision is None:
            row = conn.execute(
                "SELECT content, revision, deleted FROM ide_files WHERE link_id = ? AND path = ?"
                " ORDER BY revision DESC LIMIT 1",
                (link_id, path),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT content, revision, deleted FROM ide_files WHERE link_id = ? AND path = ?"
                " AND revision <= ? AND content IS NOT NULL ORDER BY revision DESC LIMIT 1",
                (link_id, path, revision),
            ).fetchone()
        if row is None or row["deleted"] or row["content"] is None:
            return None
        return F.unpack(row["content"]), row["revision"]

    def diff(self, conn: sqlite3.Connection, link_id: str, since: str, path: str | None) -> str:
        """A unified diff of the folder (or one file) since the link started or the last
        check. Only text the app was sent; nothing is read from disk."""
        baseline: dict[str, int] = {}
        if since == "last_check":
            event = conn.execute(
                "SELECT data_json FROM ide_events WHERE link_id = ? AND kind = 'check'"
                " ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (link_id,),
            ).fetchone()
            if event is not None:
                baseline = json.loads(event["data_json"]).get("revisions", {})
        paths = [F.clean_path(path)] if path else [f["path"] for f in self.tree(conn, link_id)]
        out: list[str] = []
        for name in paths:
            now = self.text(conn, link_id, name)
            # Revision 1 is the file as it was when linked (empty for files made later).
            old_rev = baseline.get(name, 1) if since == "last_check" and baseline else 1
            old = self.text(conn, link_id, name, old_rev)
            before, after = (old[0] if old else ""), (now[0] if now else "")
            if before == after:
                continue
            out += difflib.unified_diff(
                before.splitlines(), after.splitlines(), f"a/{name}", f"b/{name}", lineterm=""
            )
        return "\n".join(out)

    # The context block a linked thread's turns see

    def context_block(self, ctx: OwnerContext, thread_id: str) -> str:
        row = self.for_thread(ctx, thread_id)
        if row is None:
            return ""
        with self.db.read() as conn:
            if not row["revealed"]:
                pastes = _pastes(conn, row["id"])
                lines = [
                    "## Editor",
                    f"The candidate is writing their answer in their editor ({row['label']})."
                    " You can't see it until they say they're done; don't ask them to paste it.",
                ]
                if pastes:
                    lines.append(pastes)
                return "\n".join(lines)
            listing = self.tree(conn, row["id"])
            lines = [
                "## Editor (read only)",
                f"Linked folder: {row['label']}. You can read it, never change it. Point to"
                " files and lines; don't write the solution for them.",
            ]
            names = [f["path"] for f in listing]
            shown = ", ".join(names[:CONTEXT_FILES]) or "(empty so far)"
            more = f" and {len(names) - CONTEXT_FILES} more" if len(names) > CONTEXT_FILES else ""
            lines.append(f"Files ({len(names)}): {shown}{more}")
            if row["target_kind"] == "workshop":
                expected = _step_files(conn, row["target_id"])
                if expected:
                    have = set(names)
                    marks = "; ".join(
                        f"{'done' if f['path'] in have else 'missing'} {f['path']}"
                        for f in expected
                    )
                    lines.append(f"Files this step asks for: {marks}")
            problems = json.loads(row["problems_json"])
            if problems:
                lines.append("Editor problems:")
                lines += [
                    f"- {p['severity']} {p['path']}:{p['line']} {p['message']}"
                    for p in problems[:10]
                ]
            if row["active_path"]:
                current = self.text(conn, row["id"], row["active_path"])
                if current is not None:
                    excerpt, start, end = F.around(current[0], row["active_line"], CONTEXT_EXCERPT)
                    where = f" (cursor at line {row['active_line']})" if row["active_line"] else ""
                    lines.append(
                        f"Open file {row['active_path']}{where}, lines {start}-{end}:\n{excerpt}"
                    )
            pastes = _pastes(conn, row["id"])
            if pastes and row["target_kind"] == "interview":
                lines.append(pastes)
            nudge = conn.execute(
                "SELECT data_json, created_at FROM ide_events WHERE link_id = ? AND kind = 'nudge'"
                " ORDER BY created_at DESC LIMIT 1",
                (row["id"],),
            ).fetchone()
            if nudge is not None:
                data = json.loads(nudge["data_json"])
                lines.append(
                    f"Last nudge you gave in the editor ({data.get('rung', 'nudge')}):"
                    f" {data.get('question', '')}"
                )
            lines.append(
                "Tools: ide_files, ide_read_file and ide_diff read more of the folder when you"
                " need it."
            )
        return "\n".join(lines)

    # Retention

    def forget_old(self, ctx: OwnerContext | None = None) -> int:
        """Drop file text for links that ended more than the owner's keep_days ago. Quotes
        already copied into reviews and feedback stay where they are."""
        now = self.clock.now()
        dropped = 0
        with self.db.write() as conn:
            rows = conn.execute(
                "SELECT l.id, l.ended_at, COALESCE(s.keep_days, 30) AS keep FROM ide_links l"
                " LEFT JOIN ide_settings s ON s.owner_id = l.owner_id WHERE l.state = 'ended'"
                + (" AND l.owner_id = ?" if ctx else ""),
                (ctx.owner_id,) if ctx else (),
            ).fetchall()
            for row in rows:
                ended = datetime.fromisoformat(row["ended_at"])
                if now - ended >= timedelta(days=row["keep"]):
                    dropped += conn.execute(
                        "DELETE FROM ide_files WHERE link_id = ?", (row["id"],)
                    ).rowcount
        return dropped


def _trim(conn: sqlite3.Connection, link_id: str, path: str, revision: int) -> None:
    """Keep the first version (the diff baseline) and the latest MAX_REVISIONS."""
    conn.execute(
        "DELETE FROM ide_files WHERE link_id = ? AND path = ? AND revision > 1 AND revision <= ?",
        (link_id, path, revision - MAX_REVISIONS),
    )


def _clean_problems(problems: list[dict], extra: list[str]) -> list[dict]:
    out = []
    for p in problems[:MAX_PROBLEMS]:
        if not isinstance(p, dict):
            continue
        try:
            path = F.clean_path(p.get("path"))
        except DomainError:
            continue
        if F.excluded(path, extra):
            continue
        severity = p.get("severity") if p.get("severity") in SEVERITIES else "info"
        line = p.get("line") if isinstance(p.get("line"), int) else 0
        message = " ".join(str(p.get("message", "")).split())[:300]
        if message:
            out.append({"path": path, "line": line, "severity": severity, "message": message})
    order = {s: i for i, s in enumerate(SEVERITIES)}
    return sorted(out, key=lambda p: (order[p["severity"]], p["path"], p["line"]))


def _pastes(conn: sqlite3.Connection, link_id: str) -> str:
    rows = conn.execute(
        "SELECT data_json, created_at FROM ide_events WHERE link_id = ? AND kind = 'paste'"
        " ORDER BY created_at",
        (link_id,),
    ).fetchall()
    if not rows:
        return ""
    items = [
        f"{json.loads(r['data_json'])['lines']} lines into {json.loads(r['data_json'])['path']}"
        f" at {r['created_at'][11:16]}"
        for r in rows[-5:]
    ]
    return "Large pastes noted (a fact, not an accusation): " + "; ".join(items)


def _step_files(conn: sqlite3.Connection, workshop_id: str) -> list[dict]:
    step = conn.execute(
        "SELECT files_json FROM workshop_steps WHERE workshop_id = ? AND state = 'current'",
        (workshop_id,),
    ).fetchone()
    return json.loads(step["files_json"]) if step else []


def link_json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    count = conn.execute(
        "SELECT COUNT(DISTINCT path) FROM ide_files WHERE link_id = ? AND deleted = 0",
        (row["id"],),
    ).fetchone()[0]
    device = None
    if row["device_id"]:
        found = conn.execute(
            "SELECT name, editor FROM ide_devices WHERE id = ?", (row["device_id"],)
        ).fetchone()
        device = dict(found) if found else None
    return {
        "id": row["id"],
        "label": row["label"],
        "mode": row["mode"],
        "root_path": row["root_path"],
        "state": row["state"],
        "target": {"kind": row["target_kind"], "id": row["target_id"]},
        "workspace_id": row["workspace_id"],
        "thread_id": row["thread_id"],
        "view": row["view"],
        "revealed": bool(row["revealed"]),
        "device": device,
        "files": count,
        "active_path": row["active_path"],
        "problems": json.loads(row["problems_json"]),
        "excludes": json.loads(row["excludes_json"]),
        "last_sync_at": row["last_sync_at"],
        "created_at": row["created_at"],
        "ended_at": row["ended_at"],
    }
