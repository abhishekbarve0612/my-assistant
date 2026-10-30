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
from datetime import UTC, datetime

from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found, require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.provenance import link, links_to
from assistant.core.receipts import apply_once

MEMORY_KINDS = {"preference", "fact", "difficulty", "strength", "note"}
MAX_TEXT = 1_000
BASES = {"owner_statement", "observed_attempts", "assistant_hypothesis", "legacy_unknown"}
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
        **_metadata(row),
        "thread_id": row["thread_id"],
        "message_id": row["message_id"],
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
        "message_id": row["message_id"],
        "refs": json.loads(row["refs_json"]),
        **_metadata(row),
        "update_record_id": row["update_record_id"],
        "expected_revision": row["expected_revision"],
        "state": row["state"],
        "created_at": row["created_at"],
    }


def _metadata(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in ("basis", "review_after", "last_confirmed_at")}


def _basis(value: str) -> None:
    if value not in BASES:
        raise DomainError("invalid", "Unknown memory basis.")


def _kind(value: str) -> None:
    if value not in MEMORY_KINDS:
        raise DomainError("invalid", f"Unknown memory kind: {value}.")


def _review_time(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError("timezone required")
    except (TypeError, ValueError) as exc:
        raise DomainError("invalid", "Review time must include a timezone.") from exc
    return stamp(parsed.astimezone(UTC))


def freshness(row: sqlite3.Row, clock: Clock) -> str:
    if row["review_after"] and datetime.fromisoformat(row["review_after"]) <= clock.now():
        return "expired" if row["basis"] == "assistant_hypothesis" else "review_due"
    return "current" if row["last_confirmed_at"] else "unconfirmed"


def _same_evidence(
    row: sqlite3.Row, supporting: list[dict], basis: str, review_after: str | None
) -> bool:
    def canonical(items):
        return sorted({json.dumps(item, sort_keys=True) for item in items})

    return (
        row["basis"] == basis
        and row["review_after"] == review_after
        and canonical(json.loads(row["refs_json"])) == canonical(supporting)
    )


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
        basis: str = "legacy_unknown",
        review_after: str | None = None,
        thread_id: str | None = None,
        message_id: str | None = None,
    ) -> dict:
        _kind(kind)
        text = clean_text(text, "A memory", MAX_TEXT)
        derived_from = list(derived_from or [])
        supporting_refs = refs.clean(supporting_refs)
        named_parents = {ref["id"] for ref in supporting_refs if ref["kind"] == "memory"}
        supporting_refs = refs.clean(
            supporting_refs
            + [
                {"kind": "memory", "id": parent}
                for parent in dict.fromkeys(derived_from)
                if parent not in named_parents
            ]
        )
        review_after = _review_time(review_after)
        _basis(basis)
        if basis in {"owner_statement", "observed_attempts"} and origin != "owner":
            raise DomainError("invalid", "Assistant evidence requires owner confirmation.")
        if basis == "assistant_hypothesis":
            raise DomainError("invalid", "Propose a hypothesis for owner confirmation first.")
        derived_from = list(derived_from or [])
        payload = {
            "kind": kind,
            "text": text,
            "refs": supporting_refs,
            "workspace_id": workspace_id,
            "personal": personal,
            "origin": origin,
            "derived_from": derived_from,
            "basis": basis,
            "review_after": review_after,
            "thread_id": thread_id,
            "message_id": message_id,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            self._scope(conn, ctx, workspace_id)
            self._check_source(conn, ctx, workspace_id, personal, thread_id, message_id)
            self._check_refs(
                conn,
                ctx,
                supporting_refs,
                workspace_id,
                personal,
                basis,
                strict=basis != "legacy_unknown",
            )
            for parent in derived_from:
                self._check_parent(conn, ctx, parent, workspace_id, personal)
            matches = self._matches(
                conn, ctx, "memory_records", kind, text, workspace_id, personal, "active"
            )
            for row in matches:
                if _same_evidence(row, supporting_refs, basis, review_after):
                    return _record(row)
            if matches:
                # Evidence changes always need a reviewable confirmation, even through
                # the legacy direct remember entry point.
                return self._insert_proposal(
                    conn,
                    ctx,
                    kind,
                    text,
                    workspace_id,
                    personal,
                    "conversation",
                    thread_id,
                    message_id,
                    supporting_refs,
                    basis,
                    review_after,
                    matches[0],
                )
            now = stamp(self.clock.now())
            record_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO memory_records (id, owner_id, workspace_id, kind, text, refs_json,"
                " personal, origin, state, revision, created_at, updated_at, basis,"
                " review_after,"
                " last_confirmed_at, thread_id, message_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?)",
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
                    basis,
                    review_after,
                    now if origin == "owner" else None,
                    thread_id,
                    message_id,
                ),
            )
            self._link_support(
                conn, ctx, record_id, supporting_refs, derived_from, thread_id, message_id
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

    def explain(self, ctx: OwnerContext, record_id: str) -> dict:
        with self.db.read() as conn:
            row = self._active(conn, ctx, record_id)
            supporting = []
            for ref in json.loads(row["refs_json"]):
                try:
                    self._check_refs(
                        conn,
                        ctx,
                        [ref],
                        row["workspace_id"],
                        bool(row["personal"]),
                        "legacy_unknown",
                        strict=True,
                    )
                except DomainError:
                    continue
                supporting.append({**ref, "status": "available"})
            return {
                **_record(row),
                "refs": supporting,
                "supporting_refs": supporting,
                "freshness": freshness(row, self.clock),
                "can_edit": True,
                "can_forget": True,
            }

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
            self._revision(row, expected_revision)
            self._invalidate(conn, ctx, row, forget=False)
            now = stamp(self.clock.now())
            conn.execute(
                "UPDATE memory_records SET text = ?, origin = 'owner', basis = 'owner_statement',"
                " refs_json = '[]', revision = ?, last_confirmed_at = ?, updated_at = ?"
                " WHERE id = ?",
                (text, uuid.uuid4().hex, now, now, record_id),
            )
            conn.execute(
                "DELETE FROM provenance_links WHERE owner_id=? AND from_kind='memory'"
                " AND from_id=?",
                (ctx.owner_id, record_id),
            )
            return _record(self._active(conn, ctx, record_id))

        payload = {"id": record_id, "text": text, "expected_revision": expected_revision}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "memory.edit", payload, mutation, self.clock)

    def forget(self, ctx: OwnerContext, record_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._active(conn, ctx, record_id)
            forgotten = self._invalidate(conn, ctx, row, forget=True)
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
        supporting_refs: list[dict] | None = None,
        basis: str = "assistant_hypothesis",
        review_after: str | None = None,
    ) -> dict:
        """Propose new evidence or an update to the same scoped memory revision."""
        _kind(kind)
        _basis(basis)
        if basis == "owner_statement":
            raise DomainError("invalid", "A model cannot certify an owner statement.")
        if origin not in {"conversation", "session"}:
            raise DomainError("invalid", "Unknown proposal origin.")
        text = clean_text(text, "A memory", MAX_TEXT)
        supporting_refs = refs.clean(supporting_refs or [])
        review_after = _review_time(review_after)
        payload = {
            "kind": kind,
            "text": text,
            "workspace_id": workspace_id,
            "personal": personal,
            "origin": origin,
            "thread_id": thread_id,
            "message_id": message_id,
            "refs": supporting_refs,
            "basis": basis,
            "review_after": review_after,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            self._scope(conn, ctx, workspace_id)
            self._check_source(conn, ctx, workspace_id, personal, thread_id, message_id)
            self._check_refs(conn, ctx, supporting_refs, workspace_id, personal, basis, strict=True)
            active = self._matches(
                conn, ctx, "memory_records", kind, text, workspace_id, personal, "active"
            )
            for row in active:
                if _same_evidence(row, supporting_refs, basis, review_after):
                    return {"id": row["id"], "state": "already_memory"}
            return self._insert_proposal(
                conn,
                ctx,
                kind,
                text,
                workspace_id,
                personal,
                origin,
                thread_id,
                message_id,
                supporting_refs,
                basis,
                review_after,
                active[0] if active else None,
            )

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
        if text is not None:
            text = clean_text(text, "A memory", MAX_TEXT)

        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT * FROM memory_proposals WHERE id=? AND owner_id=?",
                (proposal_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("memory proposal")
            self._check_update_revision(conn, ctx, row)
            if row["state"] != "proposed":
                raise DomainError("conflict", f"This proposal was already {row['state']}.")
            self._scope(conn, ctx, row["workspace_id"])
            self._check_source(
                conn,
                ctx,
                row["workspace_id"],
                bool(row["personal"]),
                row["thread_id"],
                row["message_id"],
            )
            reworded = text is not None and text != row["text"]
            basis = "owner_statement" if reworded else row["basis"]
            supporting = [] if reworded else json.loads(row["refs_json"])
            self._check_refs(
                conn,
                ctx,
                supporting,
                row["workspace_id"],
                bool(row["personal"]),
                basis,
                strict=True,
            )
            target = row["update_record_id"]
            chosen = text if text is not None else row["text"]
            collisions = self._matches(
                conn,
                ctx,
                "memory_records",
                row["kind"],
                chosen,
                row["workspace_id"],
                bool(row["personal"]),
                "active",
            )
            if any(item["id"] != target for item in collisions):
                raise DomainError("stale_revision", "A matching memory appeared; review it first.")
            if target:
                current = conn.execute(
                    "SELECT * FROM memory_records WHERE id=? AND owner_id=?", (target, ctx.owner_id)
                ).fetchone()
                if current is None or current["state"] != "active":
                    raise DomainError(
                        "stale_revision", "The memory supporting this update changed."
                    )
                self._revision(current, row["expected_revision"])
                self._invalidate(conn, ctx, current, forget=False)
            else:
                target = uuid.uuid4().hex
            now = stamp(self.clock.now())
            revision = uuid.uuid4().hex
            chosen = text if text is not None else row["text"]
            if row["update_record_id"]:
                conn.execute(
                    "UPDATE memory_records SET text=?, refs_json=?, basis=?, review_after=?,"
                    " last_confirmed_at=?, thread_id=?, message_id=?, revision=?, updated_at=?,"
                    " origin=? WHERE id=?",
                    (
                        chosen,
                        json.dumps(supporting),
                        basis,
                        row["review_after"],
                        now,
                        row["thread_id"],
                        row["message_id"],
                        revision,
                        now,
                        "owner" if reworded else "assistant",
                        target,
                    ),
                )
                conn.execute(
                    "DELETE FROM provenance_links WHERE owner_id=? AND from_kind='memory'"
                    " AND from_id=?",
                    (ctx.owner_id, target),
                )
            else:
                conn.execute(
                    "INSERT INTO memory_records (id, owner_id, workspace_id, kind, text, refs_json,"
                    " personal, origin, state, revision, created_at, updated_at, basis,"
                    " review_after,"
                    " last_confirmed_at, thread_id, message_id)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        target,
                        ctx.owner_id,
                        row["workspace_id"],
                        row["kind"],
                        chosen,
                        json.dumps(supporting),
                        row["personal"],
                        "owner" if reworded else "assistant",
                        revision,
                        now,
                        now,
                        basis,
                        row["review_after"],
                        now,
                        row["thread_id"],
                        row["message_id"],
                    ),
                )
            self._link_support(
                conn, ctx, target, supporting, [], row["thread_id"], row["message_id"]
            )
            conn.execute(
                "UPDATE memory_proposals SET state='accepted', memory_id=?, decided_at=?,"
                " last_confirmed_at=? WHERE id=?",
                (target, now, now, proposal_id),
            )
            return _record(self._active(conn, ctx, target))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "memory.accept",
                {"id": proposal_id, "text": text},
                mutation,
                self.clock,
            )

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
        with self.db.read() as conn:
            self._check_update_revision(conn, ctx, row)
        if row["state"] != "proposed":
            raise DomainError("conflict", f"This proposal was already {row['state']}.")
        return row

    def _scope(self, conn, ctx, workspace_id) -> None:
        if not read_settings(conn, ctx)["memory_enabled"]:
            raise DomainError("conflict", "Memory is turned off.")
        if workspace_id is not None:
            require_workspace(conn, ctx, workspace_id)

    @staticmethod
    def _revision(row, expected) -> None:
        if row["revision"] != expected:
            raise DomainError(
                "stale_revision",
                "This memory changed since you opened it.",
                details={"current_revision": row["revision"]},
            )

    @staticmethod
    def _matches(conn, ctx, table, kind, text, workspace_id, personal, state):
        # Table names are constants from service code, never request data.
        rows = conn.execute(
            f"SELECT * FROM {table} WHERE owner_id=? AND workspace_id IS ?"
            " AND personal=? AND kind=? AND state=? ORDER BY created_at, rowid",
            (ctx.owner_id, workspace_id, int(personal), kind, state),
        ).fetchall()
        return [row for row in rows if _same_text(row["text"]) == _same_text(text)]

    def _insert_proposal(
        self,
        conn,
        ctx,
        kind,
        text,
        workspace_id,
        personal,
        origin,
        thread_id,
        message_id,
        supporting,
        basis,
        review_after,
        current,
    ):
        for row in self._matches(
            conn, ctx, "memory_proposals", kind, text, workspace_id, personal, "proposed"
        ):
            if (
                _same_evidence(row, supporting, basis, review_after)
                and row["update_record_id"] == (current["id"] if current else None)
                and row["expected_revision"] == (current["revision"] if current else None)
            ):
                return {"id": row["id"], "state": "already_proposal"}
        proposal_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO memory_proposals (id, owner_id, workspace_id, kind, text, personal,"
            " origin, thread_id, message_id, state, created_at, refs_json, basis, review_after,"
            " update_record_id, expected_revision)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?, ?, ?, ?, ?)",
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
                json.dumps(supporting),
                basis,
                review_after,
                current["id"] if current else None,
                current["revision"] if current else None,
            ),
        )
        return {"id": proposal_id, "state": "proposed"}

    @staticmethod
    def _check_update_revision(conn, ctx, proposal):
        if proposal["update_record_id"] is None:
            return
        current = conn.execute(
            "SELECT state, revision FROM memory_records WHERE id=? AND owner_id=?",
            (proposal["update_record_id"], ctx.owner_id),
        ).fetchone()
        if (
            current is None
            or current["state"] != "active"
            or current["revision"] != proposal["expected_revision"]
        ):
            raise DomainError("stale_revision", "The memory supporting this update changed.")

    @staticmethod
    def _check_source(conn, ctx, workspace_id, personal, thread_id, message_id):
        if message_id and not thread_id:
            raise DomainError("invalid", "A source message needs its thread.")
        if thread_id:
            row = conn.execute(
                "SELECT t.workspace_id, t.simulation, w.personal, w.archived_at FROM threads t"
                " JOIN workspaces w ON w.id=t.workspace_id AND w.owner_id=t.owner_id"
                " WHERE t.id=? AND t.owner_id=?",
                (thread_id, ctx.owner_id),
            ).fetchone()
            if (
                row is None
                or row["archived_at"] is not None
                or row["simulation"]
                or (workspace_id is not None and row["workspace_id"] != workspace_id)
                or (row["personal"] and not personal)
            ):
                raise not_found("source thread")
        if message_id:
            row = conn.execute(
                "SELECT 1 FROM messages WHERE id=? AND owner_id=? AND thread_id=?",
                (message_id, ctx.owner_id, thread_id),
            ).fetchone()
            if row is None:
                raise not_found("source message")

    def _check_support_scope(self, conn, ctx, ref, workspace_id, personal, *, strict):
        kind = ref["kind"]
        if kind == "thread":
            self._check_source(conn, ctx, workspace_id, personal, ref["id"], None)
            return
        if kind == "message":
            message = conn.execute(
                "SELECT thread_id FROM messages WHERE id=? AND owner_id=?",
                (ref["id"], ctx.owner_id),
            ).fetchone()
            if message is None:
                raise not_found("supporting message")
            self._check_source(conn, ctx, workspace_id, personal, message["thread_id"], ref["id"])
            return
        # Existing resolver booleans establish existence, not workspace or personal access.
        # Built-in evidence kinds have a checked scope path; unknown legacy refs remain
        # unverified rather than becoming certified evidence through a new metadata field.
        tables = {
            "action": "actions",
            "goal": "goals",
            "recall_item": "recall_items",
            "repair": "repair_proposals",
            "study_guide": "library_nodes",
            "my_note": "library_nodes",
            "source": "sources",
            "source_location": "sources",
        }
        table = tables.get(kind)
        if table:
            row = conn.execute(
                f"SELECT r.workspace_id, w.personal, w.archived_at FROM {table} r"
                " LEFT JOIN workspaces w ON w.id=r.workspace_id AND w.owner_id=r.owner_id"
                " WHERE r.id=? AND r.owner_id=?",
                (ref["id"], ctx.owner_id),
            ).fetchone()
            record_personal = False
            if kind in {"action", "goal", "recall_item"} and row:
                record_personal = bool(
                    conn.execute(
                        f"SELECT personal FROM {table} WHERE id=? AND owner_id=?",
                        (ref["id"], ctx.owner_id),
                    ).fetchone()[0]
                )
        elif kind == "attempt_feedback":
            row = conn.execute(
                "SELECT a.workspace_id, w.personal, w.archived_at FROM attempt_feedback f"
                " JOIN attempts a ON a.id=f.attempt_id AND a.owner_id=f.owner_id"
                " JOIN workspaces w ON w.id=a.workspace_id AND w.owner_id=a.owner_id"
                " WHERE f.id=? AND f.owner_id=?",
                (ref["id"], ctx.owner_id),
            ).fetchone()
            record_personal = False
        else:
            if strict:
                raise DomainError("invalid", "This reference has no checked memory evidence scope.")
            return
        if (
            row is None
            or row["archived_at"] is not None
            or (
                row["workspace_id"] is not None
                and workspace_id is not None
                and row["workspace_id"] != workspace_id
            )
            or ((record_personal or row["personal"]) and not personal)
        ):
            raise not_found("supporting reference")
        if strict and refs.exists(conn, ctx, ref) is not True:
            raise not_found("supporting reference")

    def _check_parent(self, conn, ctx, record_id, workspace_id, personal):
        row = self._active(conn, ctx, record_id)
        if (row["workspace_id"] is not None and row["workspace_id"] != workspace_id) or (
            row["personal"] and not personal
        ):
            raise not_found("supporting memory")
        return row

    def _check_refs(self, conn, ctx, supporting, workspace_id, personal, basis, *, strict):
        observations = 0
        for ref in supporting:
            if ref["kind"] == "memory":
                self._check_parent(conn, ctx, ref["id"], workspace_id, personal)
            elif ref["kind"] == "attempt":
                row = conn.execute(
                    "SELECT a.workspace_id, w.personal AS workspace_personal FROM attempts a"
                    " JOIN workspaces w ON w.id=a.workspace_id"
                    " WHERE a.id=? AND a.owner_id=?",
                    (ref["id"], ctx.owner_id),
                ).fetchone()
                if (
                    row is None
                    or (workspace_id is not None and row["workspace_id"] != workspace_id)
                    or (row["workspace_personal"] and not personal)
                ):
                    raise not_found("supporting attempt")
                observations += 1
            else:
                self._check_support_scope(conn, ctx, ref, workspace_id, personal, strict=strict)
        if basis == "observed_attempts" and not observations:
            raise DomainError("invalid", "An observation needs an available recorded attempt.")

    def _link_support(self, conn, ctx, record_id, supporting, parents, thread_id, message_id):
        targets = {(ref["kind"], ref["id"]) for ref in supporting}
        targets.update(("memory", parent) for parent in parents)
        if thread_id:
            targets.add(("thread", thread_id))
        if message_id:
            targets.add(("message", message_id))
        for kind, target in sorted(targets):
            link(
                conn,
                ctx,
                ("memory", record_id),
                (kind, target),
                "derived_from" if kind == "memory" else "supported_by",
                self.clock,
            )

    def _invalidate(self, conn, ctx, parent, *, forget):
        """Clear derived text and fence caches inside the correction's transaction."""
        records, pending, seen = [], [parent["id"]], set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            row = conn.execute(
                "SELECT * FROM memory_records WHERE id=? AND owner_id=?", (current, ctx.owner_id)
            ).fetchone()
            if row is None:
                continue
            records.append(row)
            pending.extend(
                item["from_id"]
                for item in links_to(conn, ctx, ("memory", current))
                if item["from_kind"] == "memory"
            )
            # Older records may have refs without registered provenance links.
            for other in conn.execute(
                "SELECT id, refs_json FROM memory_records WHERE owner_id=? AND state='active'",
                (ctx.owner_id,),
            ):
                if any(
                    ref.get("kind") == "memory" and ref.get("id") == current
                    for ref in json.loads(other["refs_json"])
                ):
                    pending.append(other["id"])
        now = stamp(self.clock.now())
        for row in records:
            if forget or row["id"] != parent["id"]:
                conn.execute(
                    "UPDATE memory_records SET state='forgotten', text='', refs_json='[]',"
                    " thread_id=NULL, message_id=NULL, revision=?, updated_at=?, forgotten_at=?"
                    " WHERE id=?",
                    (uuid.uuid4().hex, now, now, row["id"]),
                )
        scopes = {row["workspace_id"] for row in records}
        global_scope = None in scopes
        threads = conn.execute(
            "SELECT id, workspace_id FROM threads WHERE owner_id=?", (ctx.owner_id,)
        ).fetchall()
        for thread in threads:
            if global_scope or thread["workspace_id"] in scopes:
                upto = conn.execute(
                    "SELECT COUNT(*) FROM messages WHERE owner_id=? AND thread_id=?",
                    (ctx.owner_id, thread["id"]),
                ).fetchone()[0]
                conn.execute(
                    "UPDATE threads SET memory_epoch=memory_epoch+1, memory_invalidated_upto=?"
                    " WHERE id=?",
                    (upto, thread["id"]),
                )
                conn.execute("DELETE FROM thread_summaries WHERE thread_id=?", (thread["id"],))
        for job in conn.execute(
            "SELECT id, workspace_id FROM jobs WHERE owner_id=? AND kind='write_bookmark'"
            " AND state IN ('queued', 'running')",
            (ctx.owner_id,),
        ):
            if global_scope or job["workspace_id"] in scopes:
                conn.execute(
                    "UPDATE jobs SET state='cancelled', lease_owner=NULL, lease_expires_at=NULL,"
                    " result_json=NULL, error_json=?, updated_at=? WHERE id=?",
                    (
                        json.dumps({"code": "memory_changed", "message": "Memory inputs changed."}),
                        now,
                        job["id"],
                    ),
                )
        bookmark_revisions = {}
        for bookmark in conn.execute("SELECT * FROM bookmarks WHERE owner_id=?", (ctx.owner_id,)):
            selected = any(
                ref.get("kind") == "memory" and ref.get("id") in seen
                for ref in json.loads(bookmark["refs_json"])
            )
            affected = global_scope or bookmark["workspace_id"] in scopes
            if selected or (affected and bookmark["origin"] != "owner"):
                revision = uuid.uuid4().hex
                bookmark_revisions[bookmark["revision"]] = revision
                conn.execute(
                    "UPDATE bookmarks SET resolved_json='[]', difficulty=NULL, next_step=?,"
                    " revision=? WHERE seq=?",
                    ("Memory changed; choose a new next step.", revision, bookmark["seq"]),
                )
        proposal_ids = set()
        for proposal in conn.execute(
            "SELECT * FROM memory_proposals WHERE owner_id=?", (ctx.owner_id,)
        ):
            supported = any(
                ref.get("kind") == "memory" and ref.get("id") in seen
                for ref in json.loads(proposal["refs_json"])
            )
            target_gone = proposal["update_record_id"] in seen
            accepted_gone = proposal["memory_id"] in seen
            if supported or target_gone or accepted_gone:
                proposal_ids.add(proposal["id"])
                conn.execute(
                    "UPDATE memory_proposals SET state='dismissed', text='', refs_json='[]',"
                    " thread_id=NULL, message_id=NULL, decided_at=? WHERE id=?",
                    (now, proposal["id"]),
                )
        # Keep receipt hashes: retrying old writes receives a tombstone rather than
        # re-executing an operation that could restore corrected or forgotten text.
        for receipt in conn.execute(
            "SELECT request_id, operation, result_json FROM operation_receipts WHERE owner_id=?",
            (ctx.owner_id,),
        ):
            raw = receipt["result_json"]
            result = json.loads(raw)
            if receipt["operation"] == "bookmark.save":
                revision = bookmark_revisions.get(result.get("revision"))
                if revision is not None:
                    result.update(
                        resolved=[],
                        difficulty=None,
                        next_step="Memory changed; choose a new next step.",
                        revision=revision,
                    )
                    conn.execute(
                        "UPDATE operation_receipts SET result_json=? WHERE owner_id=?"
                        " AND request_id=?",
                        (json.dumps(result), ctx.owner_id, receipt["request_id"]),
                    )
                continue
            snapshot = receipt["operation"] in {
                "memory.remember",
                "memory.accept",
                "memory.edit",
                "memory.propose",
            }
            if snapshot and any(value in raw for value in seen | proposal_ids):
                conn.execute(
                    "UPDATE operation_receipts SET result_json=? WHERE owner_id=? AND request_id=?",
                    (
                        json.dumps(
                            {"id": parent["id"], "state": "forgotten" if forget else "corrected"}
                        ),
                        ctx.owner_id,
                        receipt["request_id"],
                    ),
                )
        return [row["id"] for row in records]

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
