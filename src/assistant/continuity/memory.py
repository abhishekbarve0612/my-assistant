"""Derived memory: what the assistant keeps about the owner beyond the About me profile.

Each record has supporting references and can be corrected or forgotten. A correction
replaces the text (the wrong version is not kept); forgetting clears the text and
references and also forgets any record derived from it. Memory can be turned off: records
are kept but not used, and no new ones are written. Personal (Me) records carry the
`personal` flag and stay out of learning contexts unless the owner allows it.
"""

from __future__ import annotations

import json
import sqlite3
import uuid

from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found, require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.provenance import link, links_to
from assistant.core.receipts import apply_once

MEMORY_KINDS = {"preference", "fact", "difficulty", "strength", "note"}
MAX_TEXT = 1_000
DEFAULT_SETTINGS = {"memory_enabled": True, "personal_in_learning": False}


def _record(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "kind": row["kind"],
        "text": row["text"],
        "refs": json.loads(row["refs_json"]),
        "personal": bool(row["personal"]),
        "origin": row["origin"],
        "revision": row["revision"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _proposal(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "kind": row["kind"],
        "text": row["text"],
        "personal": bool(row["personal"]),
        "origin": row["origin"],
        "thread_id": row["thread_id"],
        "state": row["state"],
        "created_at": row["created_at"],
    }


def _same_text(text: str) -> str:
    return " ".join("".join(ch for ch in text.lower() if ch.isalnum() or ch.isspace()).split())


def read_settings(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
    row = conn.execute(
        "SELECT memory_enabled, personal_in_learning FROM continuity_settings WHERE owner_id = ?",
        (ctx.owner_id,),
    ).fetchone()
    if row is None:
        return dict(DEFAULT_SETTINGS)
    return {key: bool(row[key]) for key in DEFAULT_SETTINGS}


class MemoryService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def remember(
        self,
        ctx: OwnerContext,
        kind: str,
        text: str,
        supporting_refs: list[dict],
        request_id: str,
        *,
        workspace_id: str | None = None,
        personal: bool = False,
        origin: str = "assistant",
        derived_from: list[str] | None = None,
    ) -> dict:
        if kind not in MEMORY_KINDS:
            raise DomainError("invalid", f"Unknown memory kind: {kind}.")
        text = clean_text(text, "A memory", MAX_TEXT)
        supporting_refs = refs.clean(supporting_refs)
        derived_from = list(derived_from or [])
        payload = {
            "kind": kind,
            "text": text,
            "refs": supporting_refs,
            "workspace_id": workspace_id,
            "personal": personal,
            "origin": origin,
            "derived_from": derived_from,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            if not read_settings(conn, ctx)["memory_enabled"]:
                raise DomainError("conflict", "Memory is turned off.")
            if workspace_id is not None:
                require_workspace(conn, ctx, workspace_id)
            for parent in derived_from:
                self._active(conn, ctx, parent)
            now = stamp(self.clock.now())
            record_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO memory_records (id, owner_id, workspace_id, kind, text, refs_json,"
                " personal, origin, state, revision, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
                (
                    record_id,
                    ctx.owner_id,
                    workspace_id,
                    kind,
                    text,
                    json.dumps(supporting_refs),
                    int(personal),
                    origin,
                    uuid.uuid4().hex,
                    now,
                    now,
                ),
            )
            for parent in derived_from:
                link(
                    conn, ctx, ("memory", record_id), ("memory", parent), "derived_from", self.clock
                )
            return _record(self._active(conn, ctx, record_id))

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "memory.remember", payload, mutation, self.clock
            )

    def list(self, ctx: OwnerContext, workspace_id: str | None = None) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM memory_records WHERE owner_id = ? AND state = 'active'"
                " AND (? IS NULL OR workspace_id IS NULL OR workspace_id = ?)"
                " ORDER BY created_at, rowid",
                (ctx.owner_id, workspace_id, workspace_id),
            ).fetchall()
        return [_record(row) for row in rows]

    def get(self, ctx: OwnerContext, record_id: str) -> dict:
        with self.db.read() as conn:
            return _record(self._active(conn, ctx, record_id))

    def edit(
        self,
        ctx: OwnerContext,
        record_id: str,
        text: str,
        expected_revision: str,
        request_id: str,
    ) -> dict:
        text = clean_text(text, "A memory", MAX_TEXT)

        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._active(conn, ctx, record_id)
            if row["revision"] != expected_revision:
                raise DomainError(
                    "stale_revision",
                    "This memory changed since you opened it.",
                    details={"current_revision": row["revision"]},
                )
            conn.execute(
                "UPDATE memory_records SET text = ?, origin = 'owner', revision = ?,"
                " updated_at = ? WHERE id = ?",
                (text, uuid.uuid4().hex, stamp(self.clock.now()), record_id),
            )
            return _record(self._active(conn, ctx, record_id))

        payload = {"id": record_id, "text": text, "expected_revision": expected_revision}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "memory.edit", payload, mutation, self.clock)

    def forget(self, ctx: OwnerContext, record_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            self._active(conn, ctx, record_id)
            forgotten, pending = [], [record_id]
            now = stamp(self.clock.now())
            while pending:
                current = pending.pop()
                row = conn.execute(
                    "SELECT state FROM memory_records WHERE id = ? AND owner_id = ?",
                    (current, ctx.owner_id),
                ).fetchone()
                if row is None or row["state"] != "active":
                    continue
                conn.execute(
                    "UPDATE memory_records SET state = 'forgotten', text = '', refs_json = '[]',"
                    " revision = ?, updated_at = ?, forgotten_at = ? WHERE id = ?",
                    (uuid.uuid4().hex, now, now, current),
                )
                forgotten.append(current)
                pending.extend(
                    link_row["from_id"]
                    for link_row in links_to(conn, ctx, ("memory", current))
                    if link_row["from_kind"] == "memory" and link_row["relation"] == "derived_from"
                )
            return {"id": record_id, "state": "forgotten", "also_forgotten": forgotten[1:]}

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "memory.forget", {"id": record_id}, mutation, self.clock
            )

    def settings(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            return read_settings(conn, ctx)

    def update_settings(self, ctx: OwnerContext, changes: dict, request_id: str) -> dict:
        for key, value in changes.items():
            if key not in DEFAULT_SETTINGS or not isinstance(value, bool):
                raise DomainError("invalid", f"Invalid memory setting: {key}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            merged = {**read_settings(conn, ctx), **changes}
            conn.execute(
                "INSERT INTO continuity_settings (owner_id, memory_enabled, personal_in_learning,"
                " updated_at) VALUES (?, ?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET"
                " memory_enabled = excluded.memory_enabled,"
                " personal_in_learning = excluded.personal_in_learning,"
                " updated_at = excluded.updated_at",
                (
                    ctx.owner_id,
                    int(merged["memory_enabled"]),
                    int(merged["personal_in_learning"]),
                    stamp(self.clock.now()),
                ),
            )
            return merged

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "memory.settings", changes, mutation, self.clock
            )

    # Proposals: what the assistant would like to remember, waiting for the owner's OK.

    def propose(
        self,
        ctx: OwnerContext,
        kind: str,
        text: str,
        request_id: str,
        *,
        workspace_id: str | None = None,
        personal: bool = False,
        origin: str = "conversation",
        thread_id: str | None = None,
        message_id: str | None = None,
    ) -> dict:
        """Propose a memory. Nothing is remembered until the owner accepts it; a proposal
        that repeats an active memory or an open proposal returns that one instead."""
        if kind not in MEMORY_KINDS:
            raise DomainError("invalid", f"Unknown memory kind: {kind}.")
        text = clean_text(text, "A memory", MAX_TEXT)
        payload = {"kind": kind, "text": text, "workspace_id": workspace_id, "personal": personal}

        def mutation(conn: sqlite3.Connection) -> dict:
            if not read_settings(conn, ctx)["memory_enabled"]:
                raise DomainError("conflict", "Memory is turned off.")
            if workspace_id is not None:
                require_workspace(conn, ctx, workspace_id)
            same = _same_text(text)
            for row in conn.execute(
                "SELECT id, text, 'memory' AS source FROM memory_records"
                " WHERE owner_id = ? AND state = 'active'"
                " UNION ALL SELECT id, text, 'proposal' FROM memory_proposals"
                " WHERE owner_id = ? AND state = 'proposed'",
                (ctx.owner_id, ctx.owner_id),
            ):
                if _same_text(row["text"]) == same:
                    return {"id": row["id"], "state": "already_" + row["source"]}
            proposal_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO memory_proposals (id, owner_id, workspace_id, kind, text, personal,"
                " origin, thread_id, message_id, state, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?)",
                (
                    proposal_id,
                    ctx.owner_id,
                    workspace_id,
                    kind,
                    text,
                    int(personal),
                    origin,
                    thread_id,
                    message_id,
                    stamp(self.clock.now()),
                ),
            )
            return {"id": proposal_id, "state": "proposed"}

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "memory.propose", payload, mutation, self.clock
            )

    def proposals(self, ctx: OwnerContext, *, personal: bool | None = None) -> list[dict]:
        """Open proposals, oldest first. personal=False leaves out personal (Me) ones."""
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM memory_proposals WHERE owner_id = ? AND state = 'proposed'"
                " AND (? IS NULL OR personal = ?) ORDER BY created_at, rowid",
                (ctx.owner_id, personal, int(bool(personal))),
            ).fetchall()
        return [_proposal(row) for row in rows]

    def accept_proposal(
        self, ctx: OwnerContext, proposal_id: str, request_id: str, text: str | None = None
    ) -> dict:
        """Remember a proposal, optionally corrected. Returns the new memory record."""
        row = self._proposal(ctx, proposal_id)
        record = self.remember(
            ctx,
            row["kind"],
            text if text is not None else row["text"],
            [],
            f"{request_id}:remember",
            workspace_id=row["workspace_id"],
            personal=bool(row["personal"]),
            origin="owner" if text is not None else "assistant",
        )
        with self.db.write() as conn:
            conn.execute(
                "UPDATE memory_proposals SET state = 'accepted', memory_id = ?, decided_at = ?"
                " WHERE id = ? AND state = 'proposed'",
                (record["id"], stamp(self.clock.now()), proposal_id),
            )
        return record

    def dismiss_proposal(self, ctx: OwnerContext, proposal_id: str) -> dict:
        row = self._proposal(ctx, proposal_id)
        with self.db.write() as conn:
            conn.execute(
                "UPDATE memory_proposals SET state = 'dismissed', decided_at = ?"
                " WHERE id = ? AND state = 'proposed'",
                (stamp(self.clock.now()), row["id"]),
            )
        return {"id": row["id"], "state": "dismissed"}

    def _proposal(self, ctx: OwnerContext, proposal_id: str) -> sqlite3.Row:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM memory_proposals WHERE id = ? AND owner_id = ?",
                (proposal_id, ctx.owner_id),
            ).fetchone()
        if row is None:
            raise not_found("memory proposal")
        if row["state"] != "proposed":
            raise DomainError("conflict", f"This proposal was already {row['state']}.")
        return row

    @staticmethod
    def _active(conn: sqlite3.Connection, ctx: OwnerContext, record_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM memory_records WHERE id = ? AND owner_id = ? AND state = 'active'",
            (record_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("memory")
        return row


def _resolve(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM memory_records WHERE id = ? AND owner_id = ? AND state = 'active'",
            (ref["id"], ctx.owner_id),
        ).fetchone()
        is not None
    )


refs.register("memory", _resolve)
