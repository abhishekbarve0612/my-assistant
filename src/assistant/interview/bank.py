"""The question bank (V2 task B7): questions imported from the owner's files or added by hand.

A question has numbered versions. Sessions use only approved questions, at their latest
approved version. An import adds what is new as pending, offers reworded questions as a
pending new version of the question they resemble, and links repeats to the file they were
seen in. Re-running an import changes nothing new, because every version ever seen
(rejected ones included) is matched against.
"""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.interview.extract import (
    DUPLICATE,
    KINDS,
    LEVELS,
    MAX_CHARS,
    MIN_CHARS,
    VERSION,
    Candidate,
    classify,
    normalize,
    similarity,
    topic_for,
)

ACTIONS = ("approve", "retire", "reject_version", "separate")
MAX_TOPIC = 120
MAX_NOTES = 4_000


@dataclass(frozen=True)
class SourceCandidates:
    source_id: str
    source_name: str
    candidates: list[Candidate]


class QuestionBank:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    # Reading

    def list(
        self, ctx: OwnerContext, *, state: str | None = None, kind: str | None = None
    ) -> list[dict]:
        sql = "SELECT * FROM interview_questions WHERE owner_id = ?"
        args: list = [ctx.owner_id]
        if state is not None:
            sql += " AND state = ?"
            args.append(state)
        if kind is not None:
            sql += " AND kind = ?"
            args.append(kind)
        with self.db.read() as conn:
            rows = conn.execute(sql + " ORDER BY kind, topic, created_at, rowid", args).fetchall()
            return [_question_json(conn, row) for row in rows]

    def get(self, ctx: OwnerContext, question_id: str) -> dict:
        with self.db.read() as conn:
            return _question_json(conn, _owned(conn, ctx, question_id))

    def approved(
        self,
        ctx: OwnerContext,
        kind: str,
        *,
        topic: str | None = None,
        level: str | None = None,
        include_pending: bool = False,
    ) -> list[dict]:
        """Questions a session may ask: approved ones, or pending too when the owner allows."""
        states = ("approved", "pending") if include_pending else ("approved",)
        sql = (
            "SELECT * FROM interview_questions WHERE owner_id = ? AND kind = ?"
            f" AND state IN ({', '.join('?' * len(states))})"
        )
        args: list = [ctx.owner_id, kind, *states]
        if topic:
            sql += " AND topic = ?"
            args.append(topic)
        if level:
            sql += " AND level = ?"
            args.append(level)
        with self.db.read() as conn:
            rows = conn.execute(sql + " ORDER BY created_at, rowid", args).fetchall()
            return [_question_json(conn, row) for row in rows]

    # Owner changes

    def add(
        self,
        ctx: OwnerContext,
        *,
        text: str,
        kind: str,
        topic: str,
        level: str = "basic",
        rubric_notes: str = "",
        reference_notes: str = "",
        request_id: str,
    ) -> dict:
        """A question added by hand is approved at once, unless the bank already has it."""
        text = _question_text(text)
        fields = _fields(kind=kind, topic=topic, level=level)
        notes = _notes(rubric_notes, reference_notes)
        payload = {"text": text, **fields, **notes}

        def mutation(conn: sqlite3.Connection) -> dict:
            match, score = _best_match(conn, ctx, normalize(text))
            if match is not None and score >= DUPLICATE:
                raise DomainError(
                    "conflict",
                    "That question is already in the bank.",
                    details={"question_id": match},
                )
            question_id = _insert_question(
                conn,
                ctx,
                text,
                origin="manual",
                state="approved",
                now=self._now(),
                **fields,
                **notes,
            )
            return _question_json(conn, _owned(conn, ctx, question_id))

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "interview.question.add", payload, mutation, self.clock
            )

    def update(self, ctx: OwnerContext, question_id: str, changes: dict, request_id: str) -> dict:
        """Fix kind, topic or level, or change the wording (a new approved version)."""
        allowed = {"kind", "topic", "level", "text", "rubric_notes", "reference_notes"}
        unknown = set(changes) - allowed
        if unknown:
            raise DomainError("invalid", f"Unknown field: {sorted(unknown)[0]}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _owned(conn, ctx, question_id)
            fields = _fields(
                kind=changes.get("kind", row["kind"]),
                topic=changes.get("topic", row["topic"]),
                level=changes.get("level", row["level"]),
            )
            now = self._now()
            conn.execute(
                "UPDATE interview_questions SET kind = ?, topic = ?, level = ?, updated_at = ?"
                " WHERE id = ?",
                (fields["kind"], fields["topic"], fields["level"], now, question_id),
            )
            wording = {"text", "rubric_notes", "reference_notes"} & set(changes)
            if wording:
                current = _version(conn, question_id, row["current_version"])
                text = _question_text(changes.get("text", current["text"]))
                notes = _notes(
                    changes.get("rubric_notes", current["rubric_notes"]),
                    changes.get("reference_notes", current["reference_notes"]),
                )
                number = _next_version(conn, question_id)
                _insert_version(
                    conn,
                    question_id,
                    number,
                    text,
                    origin="manual",
                    state="approved",
                    now=now,
                    **notes,
                )
                conn.execute(
                    "UPDATE interview_questions SET current_version = ? WHERE id = ?",
                    (number, question_id),
                )
            return _question_json(conn, _owned(conn, ctx, question_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "interview.question.update",
                {"id": question_id, **changes},
                mutation,
                self.clock,
            )

    def decide(self, ctx: OwnerContext, decisions: list[dict], request_id: str) -> dict:
        """Bulk approval. Each decision names a question and one of ACTIONS:

        - approve: a pending question becomes approved; a pending version becomes current.
        - retire: the question never appears in sessions again (re-imports still match it).
        - reject_version: drop the pending reworded version, keeping the question as it was.
        - separate: the pending reworded version was really a different question.
        """
        if not decisions:
            raise DomainError("invalid", "Choose at least one question.")
        for decision in decisions:
            if decision.get("action") not in ACTIONS:
                raise DomainError("invalid", f"Unknown action: {decision.get('action')}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            now = self._now()
            changed: list[str] = []
            for decision in decisions:
                row = _owned(conn, ctx, decision["question_id"])
                pending = _pending_version(conn, row["id"])
                action = decision["action"]
                if action == "approve":
                    if pending is not None:
                        _set_version_state(conn, row["id"], pending["version"], "approved")
                        conn.execute(
                            "UPDATE interview_questions SET current_version = ? WHERE id = ?",
                            (pending["version"], row["id"]),
                        )
                    if row["state"] == "pending":
                        _set_version_state(conn, row["id"], row["current_version"], "approved")
                    conn.execute(
                        "UPDATE interview_questions SET state = 'approved', updated_at = ?"
                        " WHERE id = ? AND state = 'pending'",
                        (now, row["id"]),
                    )
                elif action == "retire":
                    conn.execute(
                        "UPDATE interview_questions SET state = 'retired', updated_at = ?"
                        " WHERE id = ?",
                        (now, row["id"]),
                    )
                elif pending is None:
                    raise DomainError("invalid", "That question has no reworded version waiting.")
                elif action == "reject_version":
                    _set_version_state(conn, row["id"], pending["version"], "rejected")
                else:  # separate
                    new_id = _insert_question(
                        conn,
                        ctx,
                        pending["text"],
                        origin=pending["origin"],
                        state="pending",
                        now=now,
                        kind=row["kind"],
                        topic=row["topic"],
                        level=row["level"],
                        rubric_notes=pending["rubric_notes"],
                        reference_notes=pending["reference_notes"],
                        source_id=pending["source_id"],
                        location_id=pending["location_id"],
                    )
                    conn.execute(
                        "DELETE FROM interview_question_versions WHERE question_id = ?"
                        " AND version = ?",
                        (row["id"], pending["version"]),
                    )
                    if pending["source_id"]:
                        _move_link(conn, row["id"], new_id, pending)
                    changed.append(new_id)
                conn.execute(
                    "UPDATE interview_questions SET updated_at = ? WHERE id = ?", (now, row["id"])
                )
                changed.append(row["id"])
            return {"questions": [_question_json(conn, _owned(conn, ctx, q)) for q in changed]}

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "interview.question.decide",
                {"decisions": decisions},
                mutation,
                self.clock,
            )

    # Imports

    def merge(
        self, conn: sqlite3.Connection, ctx: OwnerContext, found: list[SourceCandidates]
    ) -> dict:
        """Match imported candidates against the bank and record them. Runs inside the import
        job's publish transaction, so two imports can't add the same question twice."""
        now = self._now()
        report = {"new": 0, "versions": 0, "duplicates": 0, "sources": len(found), "items": []}
        for source in found:
            for candidate in source.candidates:
                key = normalize(candidate.text)
                match, score = _best_match(conn, ctx, key)
                if match is not None and score >= DUPLICATE:
                    outcome = "duplicate"
                    question_id = match
                elif match is not None and score >= VERSION:
                    outcome = "version"
                    question_id = match
                    _insert_version(
                        conn,
                        match,
                        _next_version(conn, match),
                        candidate.text,
                        origin="import",
                        state="pending",
                        now=now,
                        source_id=source.source_id,
                        location_id=candidate.location_id,
                    )
                else:
                    outcome = "new"
                    question_id = _insert_question(
                        conn,
                        ctx,
                        candidate.text,
                        origin="import",
                        state="pending",
                        now=now,
                        kind=classify(candidate.text, source.source_name, candidate.heading),
                        topic=topic_for(candidate.heading, source.source_name),
                        level="basic",
                        source_id=source.source_id,
                        location_id=candidate.location_id,
                    )
                _link(conn, question_id, source.source_id, candidate.location_id, now)
                report[
                    "new"
                    if outcome == "new"
                    else "versions"
                    if outcome == "version"
                    else "duplicates"
                ] += 1
                report["items"].append(
                    {"question_id": question_id, "outcome": outcome, "text": candidate.text}
                )
        return report

    def _now(self) -> str:
        return stamp(self.clock.now())


# Rows


def _owned(conn: sqlite3.Connection, ctx: OwnerContext, question_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM interview_questions WHERE id = ? AND owner_id = ?",
        (question_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That question was not found.")
    return row


def _version(conn: sqlite3.Connection, question_id: str, number: int) -> sqlite3.Row:
    return conn.execute(
        "SELECT * FROM interview_question_versions WHERE question_id = ? AND version = ?",
        (question_id, number),
    ).fetchone()


def _pending_version(conn: sqlite3.Connection, question_id: str) -> sqlite3.Row | None:
    """A reworded version waiting for approval (never the question's own first version)."""
    return conn.execute(
        "SELECT v.* FROM interview_question_versions v JOIN interview_questions q"
        " ON q.id = v.question_id WHERE v.question_id = ? AND v.state = 'pending'"
        " AND v.version > q.current_version ORDER BY v.version DESC LIMIT 1",
        (question_id,),
    ).fetchone()


def _next_version(conn: sqlite3.Connection, question_id: str) -> int:
    row = conn.execute(
        "SELECT MAX(version) FROM interview_question_versions WHERE question_id = ?",
        (question_id,),
    ).fetchone()
    return (row[0] or 0) + 1


def _set_version_state(conn: sqlite3.Connection, question_id: str, number: int, state: str):
    conn.execute(
        "UPDATE interview_question_versions SET state = ? WHERE question_id = ? AND version = ?",
        (state, question_id, number),
    )


def _insert_question(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    text: str,
    *,
    origin: str,
    state: str,
    now: str,
    kind: str,
    topic: str,
    level: str,
    rubric_notes: str = "",
    reference_notes: str = "",
    source_id: str | None = None,
    location_id: str | None = None,
) -> str:
    question_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO interview_questions (id, owner_id, kind, topic, level, state,"
        " current_version, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)",
        (question_id, ctx.owner_id, kind, topic, level, state, now, now),
    )
    _insert_version(
        conn,
        question_id,
        1,
        text,
        origin=origin,
        state="approved" if state == "approved" else "pending",
        now=now,
        rubric_notes=rubric_notes,
        reference_notes=reference_notes,
        source_id=source_id,
        location_id=location_id,
    )
    return question_id


def _insert_version(
    conn: sqlite3.Connection,
    question_id: str,
    number: int,
    text: str,
    *,
    origin: str,
    state: str,
    now: str,
    rubric_notes: str = "",
    reference_notes: str = "",
    source_id: str | None = None,
    location_id: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO interview_question_versions (question_id, version, text, normalized,"
        " rubric_notes, reference_notes, origin, state, source_id, location_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            question_id,
            number,
            text,
            normalize(text),
            rubric_notes,
            reference_notes,
            origin,
            state,
            source_id,
            location_id,
            now,
        ),
    )


def _link(conn: sqlite3.Connection, question_id: str, source_id: str, location: str, now: str):
    conn.execute(
        "INSERT OR IGNORE INTO interview_question_sources (question_id, source_id, location_id,"
        " first_seen_at) VALUES (?, ?, ?, ?)",
        (question_id, source_id, location, now),
    )


def _move_link(conn: sqlite3.Connection, old: str, new: str, version: sqlite3.Row) -> None:
    conn.execute(
        "UPDATE OR IGNORE interview_question_sources SET question_id = ?"
        " WHERE question_id = ? AND source_id = ? AND location_id = ?",
        (new, old, version["source_id"], version["location_id"]),
    )


def _best_match(conn: sqlite3.Connection, ctx: OwnerContext, key: str) -> tuple[str | None, float]:
    """The bank question most like `key`, over every version ever recorded."""
    best, score = None, 0.0
    rows = conn.execute(
        "SELECT v.question_id, v.normalized FROM interview_question_versions v"
        " JOIN interview_questions q ON q.id = v.question_id WHERE q.owner_id = ?"
        " ORDER BY q.created_at, v.question_id, v.version",
        (ctx.owner_id,),
    ).fetchall()
    for row in rows:
        value = similarity(key, row["normalized"])
        if value > score:
            best, score = row["question_id"], value
    return best, score


def _question_json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    current = _version(conn, row["id"], row["current_version"])
    pending = _pending_version(conn, row["id"])
    sources = conn.execute(
        "SELECT s.id, s.name, l.location_id FROM interview_question_sources l"
        " JOIN sources s ON s.id = l.source_id WHERE l.question_id = ? AND s.state != 'deleted'"
        " ORDER BY l.first_seen_at, s.name, l.location_id",
        (row["id"],),
    ).fetchall()
    return {
        "id": row["id"],
        "kind": row["kind"],
        "topic": row["topic"],
        "level": row["level"],
        "state": row["state"],
        "version": row["current_version"],
        "text": current["text"],
        "rubric_notes": current["rubric_notes"],
        "reference_notes": current["reference_notes"],
        "origin": current["origin"],
        "pending_version": None
        if pending is None
        else {
            "version": pending["version"],
            "text": pending["text"],
        },
        "sources": [
            {"source_id": s["id"], "name": s["name"], "location_id": s["location_id"]}
            for s in sources
        ],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


# Checks


def _question_text(text: str) -> str:
    text = " ".join(str(text).split())
    if not MIN_CHARS <= len(text) <= MAX_CHARS:
        raise DomainError("invalid", f"A question is {MIN_CHARS} to {MAX_CHARS} characters long.")
    return text


def _fields(*, kind: str, topic: str, level: str) -> dict:
    if kind not in KINDS:
        raise DomainError("invalid", f"Unknown question kind: {kind}.")
    if level not in LEVELS:
        raise DomainError("invalid", f"Unknown level: {level}.")
    topic = " ".join(str(topic).split())
    if not 1 <= len(topic) <= MAX_TOPIC:
        raise DomainError("invalid", f"A topic is 1 to {MAX_TOPIC} characters long.")
    return {"kind": kind, "topic": topic, "level": level}


def _notes(rubric_notes: str, reference_notes: str) -> dict:
    if len(rubric_notes) > MAX_NOTES or len(reference_notes) > MAX_NOTES:
        raise DomainError("invalid", f"Notes are at most {MAX_NOTES} characters.")
    return {"rubric_notes": rubric_notes.strip(), "reference_notes": reference_notes.strip()}
