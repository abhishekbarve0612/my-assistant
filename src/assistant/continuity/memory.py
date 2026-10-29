"""Derived memory: what the assistant keeps about the owner beyond the About me profile.

Each record has supporting references, a basis (companion C1: his own statement, observed
attempts, the assistant's hypothesis, or legacy_unknown for older records) and can be corrected
or forgotten. A correction replaces the text (the wrong version is not kept) and clears every
summary, bookmark and stored result that could still carry it; forgetting clears the text and
references and also forgets any record derived from it. A fact that changed is superseded
instead (memory research R4): the new record replaces the old, which is kept, retired, for
history. Memory can be turned off: records are kept but not used, and no new ones are written.
Personal (Me) records carry the `personal` flag and stay out of learning contexts unless the
owner allows it.

Who may claim a basis: the owner may claim anything. The assistant's own say-so certifies
nothing; it proposes, and he confirms. The one exception is the save policy (memory research
D1): what he stated himself about his learning or work is saved at once (`origin` auto, undoable
for a week), and only when the record names his own message in that thread and shares its key
words, so the claim is checked against what he wrote, not taken from the model.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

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
# Live (usable) records: not forgotten and not retired. Expiry is checked against today.
LIVE = "state = 'active' AND retired_at IS NULL"
UNDO_DAYS = 7
# Words that make a stated fact sensitive enough to ask first, even in a learning space.
_SENSITIVE = re.compile(
    r"\b(health|ill|illness|sick|doctor|hospital|medical|medicine|medication|diagnos\w*|therap\w*|"
    r"disease|diabetes|thyroid|asthma|surgery|injur\w*|mental|"
    r"depress\w*|anxiety|anxious|panic|disorder|pregnan\w*|religio\w*|caste|politic\w*|"
    r"salary|debt|loan|divorce|breakup|girlfriend|boyfriend|wife|husband|mother|father|mom|"
    r"dad|sister|brother|family|password|pin)\b",
    re.IGNORECASE,
)

Listener = Callable[[sqlite3.Connection, OwnerContext, str, str], None]
_listeners: list[Listener] = []


def on_change(listener: Listener) -> None:
    """`listener(conn, ctx, record_id, change)` runs inside the transaction of every edit,
    supersede, retire, undo or forget ("edited", "retired", "forgotten")."""
    if listener not in _listeners:
        _listeners.append(listener)


def _changed(conn: sqlite3.Connection, ctx: OwnerContext, record_id: str, change: str) -> None:
    # The old wording's vector goes; retrieval.embed embeds the new one on its next round.
    conn.execute(
        "DELETE FROM chunk_embeddings WHERE kind = 'memory' AND item_key = ?", (record_id,)
    )
    for listener in list(_listeners):
        listener(conn, ctx, record_id, change)


def sensitive(text: str) -> bool:
    return bool(_SENSITIVE.search(text))


def _date(value: str | None, field: str) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError) as exc:
        raise DomainError("invalid", f"{field} must be a date (YYYY-MM-DD).") from exc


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
        "event_on": row["event_on"],
        "valid_until": row["valid_until"],
        "retired_at": row["retired_at"],
        "replaced_by": row["replaced_by"],
        "pinned": bool(row["pinned"]),
        "returns": row["returns"],
        "uses": row["uses"],
        "last_used_at": row["last_used_at"],
        "node_id": row["node_id"],
        "lasting": lasting(row),
        "undo_until": undo_until(row),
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
        "op": row["op"],
        "update_record_id": row["update_record_id"],
        "expected_revision": row["expected_revision"],
        "event_on": row["event_on"],
        "valid_until": row["valid_until"],
        "source": row["source"],
        "state": row["state"],
        "created_at": row["created_at"],
    }


def _metadata(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in ("basis", "review_after", "last_confirmed_at")}


# A memory he came back to in two or more later sessions, or pinned, is lasting: always a
# candidate for the sketch and never suggested for clearing (chatty's promotion rule; only his
# own returns count, never the assistant bringing it up).
LASTING_RETURNS = 2


def lasting(row) -> bool:
    return bool(row["pinned"]) or row["returns"] >= LASTING_RETURNS


def undo_until(row) -> str | None:
    if row["origin"] != "auto" or row["state"] != "active":
        return None
    made = datetime.fromisoformat(row["created_at"])
    return (made + timedelta(days=UNDO_DAYS)).isoformat()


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


def own_words(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    thread_id: str | None,
    message_id: str | None,
    text: str,
) -> bool:
    """True when `message_id` is his own message in `thread_id` and the memory shares its key
    words (two, or all when either has fewer): the check behind a saved owner statement."""
    if not (thread_id and message_id):
        return False
    row = conn.execute(
        "SELECT text FROM messages WHERE id = ? AND owner_id = ? AND thread_id = ?"
        " AND role = 'user'",
        (message_id, ctx.owner_id, thread_id),
    ).fetchone()
    if row is None:
        return False
    words = {_stem(w) for w in key_words(text)}
    shared = words & {_stem(w) for w in key_words(row["text"])}
    return bool(words) and len(shared) >= min(2, len(words))


def _stem(word: str) -> str:
    """Rough English stem, enough that "works" matches "work" and "prefers" "preferred"."""
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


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
        event_on: str | None = None,
        valid_until: str | None = None,
        node_id: str | None = None,
        study_session_id: str | None = None,
    ) -> dict:
        _kind(kind)
        text = clean_text(text, "A memory", MAX_TEXT)
        derived_from = list(derived_from or [])
        supporting_refs = self._with_parents(refs.clean(supporting_refs), derived_from)
        review_after = _review_time(review_after)
        _basis(basis)
        if origin != "auto":
            _authority(basis, origin)
        event_on, valid_until = _date(event_on, "event_on"), _date(valid_until, "valid_until")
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
            "event_on": event_on,
            "valid_until": valid_until,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            self._scope(conn, ctx, workspace_id)
            self._check_source(conn, ctx, workspace_id, personal, thread_id, message_id)
            self._check_refs(
                conn, ctx, supporting_refs, workspace_id, personal, basis,
                strict=basis != "legacy_unknown",
            )  # fmt: skip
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
                    conn, ctx, kind, text, workspace_id, personal, "conversation", thread_id,
                    message_id, supporting_refs, basis, review_after, matches[0],
                )  # fmt: skip
            row = self._insert(
                conn, ctx, kind, text, supporting_refs, workspace_id=workspace_id,
                personal=personal, origin=origin, derived_from=derived_from, basis=basis,
                review_after=review_after, thread_id=thread_id, message_id=message_id,
                event_on=event_on, valid_until=valid_until, node_id=node_id,
                study_session_id=study_session_id,
            )  # fmt: skip
            return _record(row)

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "memory.remember", payload, mutation, self.clock
            )

    def _insert(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        kind: str,
        text: str,
        supporting_refs: list[dict],
        *,
        workspace_id: str | None,
        personal: bool,
        origin: str,
        derived_from: list[str],
        basis: str,
        review_after: str | None = None,
        thread_id: str | None = None,
        message_id: str | None = None,
        event_on: str | None = None,
        valid_until: str | None = None,
        node_id: str | None = None,
        study_session_id: str | None = None,
        confirmed: bool = False,
    ) -> sqlite3.Row:
        """Check and insert one live record inside the caller's transaction. `confirmed`: the
        owner just accepted it, so no further authority is needed and it counts as confirmed.
        Callers have already looked for a live duplicate."""
        self._scope(conn, ctx, workspace_id)
        self._check_source(conn, ctx, workspace_id, personal, thread_id, message_id)
        self._check_refs(
            conn, ctx, supporting_refs, workspace_id, personal, basis,
            strict=basis != "legacy_unknown",
        )  # fmt: skip
        for parent in derived_from:
            self._check_parent(conn, ctx, parent, workspace_id, personal)
        if not confirmed:
            if origin == "auto" and basis == "owner_statement":
                if not own_words(conn, ctx, thread_id, message_id, text):
                    raise DomainError(
                        "invalid", "A saved statement must come from the owner's own message."
                    )
            else:
                _authority(basis, origin)
        now = stamp(self.clock.now())
        record_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO memory_records (id, owner_id, workspace_id, kind, text, refs_json,"
            " personal, origin, state, revision, created_at, updated_at, basis, review_after,"
            " last_confirmed_at, thread_id, message_id, event_on, valid_until, node_id,"
            " study_session_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record_id, ctx.owner_id, workspace_id, kind, text, json.dumps(supporting_refs),
                int(personal), origin, uuid.uuid4().hex, now, now, basis, review_after,
                now if confirmed or origin == "owner" else None, thread_id, message_id,
                event_on, valid_until, node_id, study_session_id,
            ),
        )  # fmt: skip
        self._link_support(
            conn, ctx, record_id, supporting_refs, derived_from, thread_id, message_id
        )
        return self._active(conn, ctx, record_id)

    def list(
        self, ctx: OwnerContext, workspace_id: str | None = None, *, history: bool = False
    ) -> list[dict]:
        """Live records (and, with `history`, retired ones too), oldest first."""
        live = "state = 'active'" if history else LIVE
        with self.db.read() as conn:
            rows = conn.execute(
                f"SELECT * FROM memory_records WHERE owner_id = ? AND {live}"
                " AND (? IS NULL OR workspace_id IS NULL OR workspace_id = ?)"
                " ORDER BY created_at, rowid",
                (ctx.owner_id, workspace_id, workspace_id),
            ).fetchall()
        return [_record(row) for row in rows]

    def get(self, ctx: OwnerContext, record_id: str) -> dict:
        with self.db.read() as conn:
            return _record(self._existing(conn, ctx, record_id))

    def explain(self, ctx: OwnerContext, record_id: str) -> dict:
        with self.db.read() as conn:
            row = self._existing(conn, ctx, record_id)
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
                "can_edit": row["retired_at"] is None,
                "can_forget": True,
            }

    def edit(
        self,
        ctx: OwnerContext,
        record_id: str,
        text: str,
        expected_revision: str,
        request_id: str,
        *,
        event_on: str | None = None,
        valid_until: str | None = None,
    ) -> dict:
        """Correct a memory: the wrong wording is not kept (use `supersede` for a fact that
        changed), and everything that could still carry it is cleared first."""
        text = clean_text(text, "A memory", MAX_TEXT)
        event_on, valid_until = _date(event_on, "event_on"), _date(valid_until, "valid_until")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._active(conn, ctx, record_id)
            self._revision(row, expected_revision)
            self._invalidate(conn, ctx, row, forget=False)
            now = stamp(self.clock.now())
            conn.execute(
                "UPDATE memory_records SET text = ?, origin = 'owner', basis = 'owner_statement',"
                " refs_json = '[]', revision = ?, last_confirmed_at = ?, updated_at = ?,"
                " event_on = COALESCE(?, event_on), valid_until = COALESCE(?, valid_until)"
                " WHERE id = ?",
                (text, uuid.uuid4().hex, now, now, event_on, valid_until, record_id),
            )
            conn.execute(
                "DELETE FROM provenance_links WHERE owner_id=? AND from_kind='memory'"
                " AND from_id=?",
                (ctx.owner_id, record_id),
            )
            return _record(self._active(conn, ctx, record_id))

        payload = {"id": record_id, "text": text, "expected_revision": expected_revision}
        if event_on or valid_until:
            payload |= {"event_on": event_on, "valid_until": valid_until}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "memory.edit", payload, mutation, self.clock)

    def supersede(
        self,
        ctx: OwnerContext,
        record_id: str,
        text: str,
        request_id: str,
        *,
        expected_revision: str | None = None,
        basis: str = "owner_statement",
        origin: str = "owner",
        thread_id: str | None = None,
        message_id: str | None = None,
        event_on: str | None = None,
        valid_until: str | None = None,
    ) -> dict:
        """A fact changed ("the interview moved to Monday"): a new record replaces the old,
        which is kept, retired, for history. Returns the new record. The same authority rules
        as `remember` apply to the new record."""
        text = clean_text(text, "A memory", MAX_TEXT)
        _basis(basis)
        if origin != "auto":
            _authority(basis, origin)
        event_on, valid_until = _date(event_on, "event_on"), _date(valid_until, "valid_until")

        def mutation(conn: sqlite3.Connection) -> dict:
            old = self._active(conn, ctx, record_id)
            if expected_revision is not None:
                self._revision(old, expected_revision)
            new = self.supersede_in(
                conn, ctx, old, text, basis=basis, origin=origin, thread_id=thread_id,
                message_id=message_id, event_on=event_on, valid_until=valid_until,
            )  # fmt: skip
            return _record(new)

        payload = {"id": record_id, "text": text, "basis": basis, "origin": origin,
                   "event_on": event_on, "valid_until": valid_until,
                   "expected_revision": expected_revision}  # fmt: skip
        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "memory.supersede", payload, mutation, self.clock
            )

    def supersede_in(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        old: sqlite3.Row,
        text: str,
        *,
        basis: str,
        origin: str,
        thread_id: str | None = None,
        message_id: str | None = None,
        event_on: str | None = None,
        valid_until: str | None = None,
        study_session_id: str | None = None,
        confirmed: bool = False,
    ) -> sqlite3.Row:
        """`supersede` inside a caller's transaction (the session pass, an accepted update)."""
        for row in self._matches(
            conn, ctx, "memory_records", old["kind"], text, old["workspace_id"],
            bool(old["personal"]), "active",
        ):  # fmt: skip
            if row["id"] != old["id"]:
                raise DomainError("stale_revision", "A matching memory appeared; review it first.")
        # A reworded fact keeps only evidence that is not his old wording's own message.
        supporting = [] if basis == "owner_statement" else json.loads(old["refs_json"])
        new = self._insert(
            conn, ctx, old["kind"], text, supporting, workspace_id=old["workspace_id"],
            personal=bool(old["personal"]), origin=origin, derived_from=[], basis=basis,
            thread_id=thread_id, message_id=message_id, event_on=event_on,
            valid_until=valid_until, node_id=old["node_id"], study_session_id=study_session_id,
            confirmed=confirmed,
        )  # fmt: skip
        # What he kept coming back to stays earned by the newer wording of the same fact.
        conn.execute(
            "UPDATE memory_records SET returns = ?, pinned = ?, uses = ? WHERE id = ?",
            (old["returns"], old["pinned"], old["uses"], new["id"]),
        )
        self._retire(conn, ctx, old["id"], replaced_by=new["id"])
        return self._active(conn, ctx, new["id"])

    def retire(self, ctx: OwnerContext, record_id: str, request_id: str) -> dict:
        """No longer true, and nothing replaces it. Kept for history, out of every prompt."""

        def mutation(conn: sqlite3.Connection) -> dict:
            self._active(conn, ctx, record_id)
            self._retire(conn, ctx, record_id)
            return _record(self._existing(conn, ctx, record_id))

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "memory.retire", {"id": record_id}, mutation, self.clock
            )

    def _retire(
        self, conn: sqlite3.Connection, ctx: OwnerContext, record_id: str,
        replaced_by: str | None = None,
    ) -> None:  # fmt: skip
        now = stamp(self.clock.now())
        conn.execute(
            "UPDATE memory_records SET retired_at = ?, replaced_by = ?, revision = ?,"
            " updated_at = ? WHERE id = ?",
            (now, replaced_by, uuid.uuid4().hex, now, record_id),
        )
        _changed(conn, ctx, record_id, "retired")

    def pin(self, ctx: OwnerContext, record_id: str, pinned: bool) -> dict:
        with self.db.write() as conn:
            self._active(conn, ctx, record_id)
            conn.execute(
                "UPDATE memory_records SET pinned = ?, updated_at = ? WHERE id = ?",
                (int(pinned), stamp(self.clock.now()), record_id),
            )
            return _record(self._active(conn, ctx, record_id))

    def undo(self, ctx: OwnerContext, record_id: str, request_id: str) -> dict:
        """Take back a memory that was saved without asking (within a week). It is forgotten,
        not retired: he said it shouldn't have been kept."""
        record = self.get(ctx, record_id)
        if record["undo_until"] is None:
            raise DomainError("conflict", "Only a memory saved on its own can be undone.")
        if record["undo_until"] < stamp(self.clock.now()):
            raise DomainError("conflict", "Undo is only offered for a week; forget it instead.")
        with self.db.write() as conn:
            # An automatic update put this in place of an older wording: bring that one back.
            conn.execute(
                "UPDATE memory_records SET retired_at = NULL, replaced_by = NULL, revision = ?,"
                " updated_at = ? WHERE owner_id = ? AND replaced_by = ? AND state = 'active'",
                (uuid.uuid4().hex, stamp(self.clock.now()), ctx.owner_id, record_id),
            )
        return self.forget(ctx, record_id, request_id) | {"undone": True}

    def forget(self, ctx: OwnerContext, record_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._existing(conn, ctx, record_id)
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

    # The save policy (memory research D1)

    def save_or_propose(
        self,
        ctx: OwnerContext,
        kind: str,
        text: str,
        request_id: str,
        *,
        stated: bool,
        workspace_id: str | None = None,
        personal: bool = False,
        about_others: bool = False,
        origin: str = "conversation",
        thread_id: str | None = None,
        message_id: str | None = None,
        event_on: str | None = None,
        valid_until: str | None = None,
        study_session_id: str | None = None,
        source: str = "",
    ) -> dict:
        """Save at once what he stated himself about his learning or work; propose the rest.

        `stated` is the model's reading; it counts only when his own message (`message_id` in
        `thread_id`) bears it out. Returns {"state": "saved", "memory": ...} or the proposal's
        {"id", "state"}. A repeat of a live memory in the same scope returns
        {"state": "already_memory"}."""
        _kind(kind)
        text = clean_text(text, "A memory", MAX_TEXT)
        with self.db.read() as conn:
            grounded = stated and own_words(conn, ctx, thread_id, message_id, text)
        if not grounded or personal or about_others or sensitive(text):
            return self.propose(
                ctx, kind, text, request_id, workspace_id=workspace_id, personal=personal,
                origin=origin, thread_id=thread_id, message_id=message_id,
                basis="owner_statement" if grounded else "assistant_hypothesis",
                event_on=event_on, valid_until=valid_until, source=source,
            )  # fmt: skip
        with self.db.read() as conn:
            same = self._same_live(conn, ctx, text, workspace_id, personal, kind)
        if same is not None:
            return {"id": same, "state": "already_memory"}
        record = self.remember(
            ctx, kind, text, [], request_id, workspace_id=workspace_id, personal=personal,
            origin="auto", basis="owner_statement", event_on=event_on, valid_until=valid_until,
            study_session_id=study_session_id, thread_id=thread_id, message_id=message_id,
        )  # fmt: skip
        return {"id": record["id"], "state": "saved", "memory": record}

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
        op: str = "add",
        target_id: str | None = None,
        event_on: str | None = None,
        valid_until: str | None = None,
        source: str = "",
    ) -> dict:
        """Propose new evidence, an update to the same scoped memory revision, or (`op`
        update or retire on `target_id`) a change to a fact. Nothing changes until the owner
        accepts; a proposal that repeats a live memory or an open proposal returns that one."""
        _kind(kind)
        _basis(basis)
        if origin not in {"conversation", "session"}:
            raise DomainError("invalid", "Unknown proposal origin.")
        if op not in {"add", "update", "retire"} or (op != "add" and not target_id):
            raise DomainError("invalid", "An update or retire proposal needs a target memory.")
        if basis == "owner_statement" and not (thread_id and message_id):
            raise DomainError("invalid", "A model cannot certify an owner statement.")
        text = clean_text(text, "A memory", MAX_TEXT)
        supporting_refs = refs.clean(supporting_refs or [])
        review_after = _review_time(review_after)
        event_on, valid_until = _date(event_on, "event_on"), _date(valid_until, "valid_until")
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
        if op != "add" or event_on or valid_until:
            payload |= {"op": op, "target_id": target_id, "event_on": event_on,
                        "valid_until": valid_until}  # fmt: skip

        def mutation(conn: sqlite3.Connection) -> dict:
            return self.propose_in(
                conn, ctx, kind, text, workspace_id=workspace_id, personal=personal,
                origin=origin, thread_id=thread_id, message_id=message_id,
                supporting_refs=supporting_refs, basis=basis, review_after=review_after, op=op,
                target_id=target_id, event_on=event_on, valid_until=valid_until, source=source,
            )  # fmt: skip

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "memory.propose", payload, mutation, self.clock
            )

    def propose_in(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        kind: str,
        text: str,
        *,
        workspace_id: str | None,
        personal: bool,
        origin: str,
        thread_id: str | None = None,
        message_id: str | None = None,
        supporting_refs: list[dict] | None = None,
        basis: str = "assistant_hypothesis",
        review_after: str | None = None,
        op: str = "add",
        target_id: str | None = None,
        event_on: str | None = None,
        valid_until: str | None = None,
        source: str = "",
    ) -> dict:
        """`propose` inside a caller's transaction (the session memory pass applies here)."""
        supporting_refs = supporting_refs or []
        if basis == "owner_statement" and not own_words(conn, ctx, thread_id, message_id, text):
            raise DomainError("invalid", "A model cannot certify an owner statement.")
        self._scope(conn, ctx, workspace_id)
        self._check_source(conn, ctx, workspace_id, personal, thread_id, message_id)
        self._check_refs(conn, ctx, supporting_refs, workspace_id, personal, basis, strict=True)
        if op != "add":
            current = self._active(conn, ctx, target_id)
            if current["workspace_id"] != workspace_id or bool(current["personal"]) != personal:
                raise not_found("memory")
        else:
            active = self._matches(
                conn, ctx, "memory_records", kind, text, workspace_id, personal, "active"
            )
            for row in active:
                if _same_evidence(row, supporting_refs, basis, review_after):
                    return {"id": row["id"], "state": "already_memory"}
            current = active[0] if active else None
        return self._insert_proposal(
            conn, ctx, kind, text, workspace_id, personal, origin, thread_id, message_id,
            supporting_refs, basis, review_after, current, op=op, event_on=event_on,
            valid_until=valid_until, source=source,
        )  # fmt: skip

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
        """Apply a proposal, optionally reworded, and return the resulting memory record. A
        proposal whose memory changed since it was made is refused (stale_revision)."""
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
            now = stamp(self.clock.now())
            if row["op"] == "retire":
                self._retire(conn, ctx, target)
                return self._accepted(conn, ctx, proposal_id, target, now)
            if row["op"] == "update":
                current = self._active(conn, ctx, target)
                new = self.supersede_in(
                    conn, ctx, current, chosen, basis=basis,
                    origin="owner" if reworded else "assistant", thread_id=row["thread_id"],
                    message_id=row["message_id"], event_on=row["event_on"],
                    valid_until=row["valid_until"], confirmed=True,
                )  # fmt: skip
                return self._accepted(conn, ctx, proposal_id, new["id"], now)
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
                conn.execute(
                    "UPDATE memory_records SET text=?, refs_json=?, basis=?, review_after=?,"
                    " last_confirmed_at=?, thread_id=?, message_id=?, revision=?, updated_at=?,"
                    " origin=?, event_on=COALESCE(?, event_on),"
                    " valid_until=COALESCE(?, valid_until) WHERE id=?",
                    (
                        chosen,
                        json.dumps(supporting),
                        basis,
                        row["review_after"],
                        now,
                        row["thread_id"],
                        row["message_id"],
                        uuid.uuid4().hex,
                        now,
                        "owner" if reworded else "assistant",
                        row["event_on"],
                        row["valid_until"],
                        target,
                    ),
                )
                conn.execute(
                    "DELETE FROM provenance_links WHERE owner_id=? AND from_kind='memory'"
                    " AND from_id=?",
                    (ctx.owner_id, target),
                )
                self._link_support(
                    conn, ctx, target, supporting, [], row["thread_id"], row["message_id"]
                )
                _changed(conn, ctx, target, "edited")
            else:
                target = self._insert(
                    conn, ctx, row["kind"], chosen, supporting,
                    workspace_id=row["workspace_id"], personal=bool(row["personal"]),
                    origin="owner" if reworded else "assistant", derived_from=[], basis=basis,
                    review_after=row["review_after"], thread_id=row["thread_id"],
                    message_id=row["message_id"], event_on=row["event_on"],
                    valid_until=row["valid_until"], confirmed=True,
                )["id"]  # fmt: skip
            return self._accepted(conn, ctx, proposal_id, target, now)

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

    def _accepted(self, conn, ctx, proposal_id: str, record_id: str, now: str) -> dict:
        conn.execute(
            "UPDATE memory_proposals SET state='accepted', memory_id=?, decided_at=?,"
            " last_confirmed_at=? WHERE id=?",
            (record_id, now, now, proposal_id),
        )
        return _record(self._existing(conn, ctx, record_id))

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

    # Use: which memories reached a reply, and which of them it used

    def note_use(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        message_id: str,
        shown: list[dict],
        reply: str,
        study_session_id: str | None,
    ) -> list[str]:
        """Record the memories a reply was shown; mark the ones it used (shared rare words with
        the reply). A used memory that his own message brought up (`direct`) in a later session
        than it was saved counts as a return, once per session. Returns the used ids."""
        used = []
        now = stamp(self.clock.now())
        for item in shown:
            hit = mentions(item["text"], reply)
            conn.execute(
                "INSERT OR IGNORE INTO message_memories (owner_id, message_id, item_kind, item_id,"
                " used, direct) VALUES (?, ?, ?, ?, ?, ?)",
                (ctx.owner_id, message_id, item.get("item_kind", "memory"), item["id"], int(hit),
                 int(bool(item.get("direct")))),
            )  # fmt: skip
            if not hit or item.get("item_kind", "memory") != "memory":
                continue
            used.append(item["id"])
            conn.execute(
                "UPDATE memory_records SET uses = uses + 1, last_used_at = ? WHERE id = ?",
                (now, item["id"]),
            )
            if item.get("direct") and study_session_id:
                conn.execute(
                    "UPDATE memory_records SET returns = returns + 1, last_return_session = ?"
                    " WHERE id = ? AND last_return_session IS NOT ?"
                    " AND study_session_id IS NOT ?",
                    (study_session_id, item["id"], study_session_id, study_session_id),
                )
        return used

    def used_by(self, ctx: OwnerContext, message_id: str) -> list[dict]:
        """"Why did you say that?": the memories a reply was shown and which it used."""
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT mm.item_kind, mm.item_id, mm.used, r.text, r.kind, r.state, r.retired_at"
                " FROM message_memories mm LEFT JOIN memory_records r"
                " ON mm.item_kind = 'memory' AND r.id = mm.item_id"
                " WHERE mm.owner_id = ? AND mm.message_id = ? ORDER BY mm.used DESC, mm.rowid",
                (ctx.owner_id, message_id),
            ).fetchall()
        return [
            {"kind": r["item_kind"], "id": r["item_id"], "used": bool(r["used"]),
             "text": r["text"] if r["state"] == "active" else "", "memory_kind": r["kind"],
             "retired": r["retired_at"] is not None}
            for r in rows
            if r["item_kind"] != "memory" or r["state"] is not None
        ]  # fmt: skip

    # Internals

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
    def _with_parents(supporting: list[dict], derived_from: list[str]) -> list[dict]:
        named = {ref["id"] for ref in supporting if ref["kind"] == "memory"}
        return refs.clean(
            supporting
            + [
                {"kind": "memory", "id": parent}
                for parent in dict.fromkeys(derived_from)
                if parent not in named
            ]
        )

    @staticmethod
    def _matches(conn, ctx, table, kind, text, workspace_id, personal, state):
        # Table names are constants from service code, never request data. Retired records
        # are history, not duplicates.
        live = " AND retired_at IS NULL" if table == "memory_records" else ""
        rows = conn.execute(
            f"SELECT * FROM {table} WHERE owner_id=? AND workspace_id IS ?"
            f" AND personal=? AND kind=? AND state=?{live} ORDER BY created_at, rowid",
            (ctx.owner_id, workspace_id, int(personal), kind, state),
        ).fetchall()
        return [row for row in rows if _same_text(row["text"]) == _same_text(text)]

    @staticmethod
    def _same_live(
        conn: sqlite3.Connection, ctx: OwnerContext, text: str, workspace_id: str | None,
        personal: bool, kind: str,
    ) -> str | None:  # fmt: skip
        """A live memory with the same words in the same scope (companion C1's identity)."""
        found = MemoryService._matches(
            conn, ctx, "memory_records", kind, text, workspace_id, personal, "active"
        )
        return found[0]["id"] if found else None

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
        *,
        op: str = "add",
        event_on: str | None = None,
        valid_until: str | None = None,
        source: str = "",
    ):
        for row in self._matches(
            conn, ctx, "memory_proposals", kind, text, workspace_id, personal, "proposed"
        ):
            if (
                _same_evidence(row, supporting, basis, review_after)
                and row["op"] == op
                and row["update_record_id"] == (current["id"] if current else None)
                and row["expected_revision"] == (current["revision"] if current else None)
            ):
                return {"id": row["id"], "state": "already_proposal"}
        proposal_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO memory_proposals (id, owner_id, workspace_id, kind, text, personal,"
            " origin, thread_id, message_id, state, created_at, refs_json, basis, review_after,"
            " update_record_id, expected_revision, op, event_on, valid_until, source)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                proposal_id, ctx.owner_id, workspace_id, kind, text, int(personal), origin,
                thread_id, message_id, stamp(self.clock.now()), json.dumps(supporting), basis,
                review_after, current["id"] if current else None,
                current["revision"] if current else None, op, event_on, valid_until, source,
            ),
        )  # fmt: skip
        return {"id": proposal_id, "state": "proposed"}

    @staticmethod
    def _check_update_revision(conn, ctx, proposal):
        if proposal["update_record_id"] is None:
            return
        current = conn.execute(
            "SELECT state, revision, retired_at FROM memory_records WHERE id=? AND owner_id=?",
            (proposal["update_record_id"], ctx.owner_id),
        ).fetchone()
        if (
            current is None
            or current["state"] != "active"
            or current["retired_at"] is not None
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
            if row is None or row["state"] != "active":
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
            if forget:
                # Older wordings of a forgotten fact go with it.
                pending.extend(
                    r["id"]
                    for r in conn.execute(
                        "SELECT id FROM memory_records WHERE owner_id = ? AND replaced_by = ?",
                        (ctx.owner_id, current),
                    )
                )
        now = stamp(self.clock.now())
        for row in records:
            if forget or row["id"] != parent["id"]:
                conn.execute(
                    "UPDATE memory_records SET state='forgotten', text='', refs_json='[]',"
                    " thread_id=NULL, message_id=NULL, revision=?, updated_at=?, forgotten_at=?"
                    " WHERE id=?",
                    (uuid.uuid4().hex, now, now, row["id"]),
                )
                _changed(conn, ctx, row["id"], "forgotten")
            else:
                _changed(conn, ctx, row["id"], "edited")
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
                "memory.supersede",
                "memory.retire",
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
        """A live record: not forgotten, not retired."""
        row = conn.execute(
            f"SELECT * FROM memory_records WHERE id = ? AND owner_id = ? AND {LIVE}",
            (record_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("memory")
        return row

    @staticmethod
    def _existing(conn: sqlite3.Connection, ctx: OwnerContext, record_id: str) -> sqlite3.Row:
        """A record that is not forgotten (retired ones included, for history)."""
        row = conn.execute(
            "SELECT * FROM memory_records WHERE id = ? AND owner_id = ? AND state = 'active'",
            (record_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("memory")
        return row


def _authority(basis: str, origin: str) -> None:
    """Who may claim a basis outside the save policy: the owner anything; the assistant only
    legacy_unknown, and a hypothesis only through a proposal he confirms."""
    if basis in {"owner_statement", "observed_attempts"} and origin != "owner":
        raise DomainError("invalid", "Assistant evidence requires owner confirmation.")
    if basis == "assistant_hypothesis":
        raise DomainError("invalid", "Propose a hypothesis for owner confirmation first.")


# Words too common to show that a reply used a memory.
_COMMON = frozenset(
    """about after also always and any are because been before being both but can could did
    does doing done for from had has have having her here him his how into its just like
    likes made make more most much must not now only other over prefer prefers really said
    same should some such than that the their them then there these they this those through
    uses using very want wants was were what when where which while who will with would you
    your owner he she him his her""".split()
)


def key_words(text: str) -> set[str]:
    return {
        w for w in (w.strip(".-") for w in re.findall(r"[\w+#.-]+", text.lower()))
        if len(w) > 3 and w not in _COMMON and not w.isdigit()
    }  # fmt: skip


def mentions(memory_text: str, reply: str) -> bool:
    """Conservative: the reply shares two key words with the memory (or its only one)."""
    words = key_words(memory_text)
    if not words:
        return False
    found = words & key_words(reply)
    return len(found) >= min(2, len(words))


def _resolve(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            f"SELECT 1 FROM memory_records WHERE id = ? AND owner_id = ? AND {LIVE}",
            (ref["id"], ctx.owner_id),
        ).fetchone()
        is not None
    )


refs.register("memory", _resolve)
