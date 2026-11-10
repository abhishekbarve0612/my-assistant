"""Interview sessions (V2 task B8): a timed run of questions in its own interviewer thread.

A session is running, paused, ended, or switched to tutoring. The server owns the clock: a
running session has a deadline, and a paused one keeps the seconds it had left, so pausing
(or the app being stopped) never uses up interview time. Once the deadline passes, the next
message ends the session politely instead of starting a turn. Every question asked, hint and
switch is an event, so feedback can count the help used and a reconnect can pick up where
the session was.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.interview.bank import QuestionBank
from assistant.interview.extract import KINDS, LEVELS
from assistant.learning import fsrs

MODES = ("interviewer", "practice", "retrospective")
HINT_POLICIES = ("none", "on_request", "guided")
LIVE = ("running", "paused")
# Default timebox in minutes, and how many questions fit in it, per kind.
TIMEBOX = {"dsa": 45, "lld": 45, "hld": 45, "java_spring": 20, "hr": 30, "screening": 20}
QUESTIONS = {"dsa": 2, "lld": 1, "hld": 1, "java_spring": 4, "hr": 4, "screening": 5}
KINDS_FOR_SESSIONS = tuple(k for k in KINDS if k != "unsorted")
TITLES = {
    "dsa": "DSA",
    "java_spring": "Java and Spring Boot",
    "lld": "Low-level design",
    "hld": "High-level design",
    "hr": "HR round",
    "screening": "Screening round",
}


class InterviewSessions:
    def __init__(self, db: Database, clock: Clock, bank: QuestionBank) -> None:
        self.db = db
        self.clock = clock
        self.bank = bank

    # Starting

    def start(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        *,
        kind: str,
        level: str = "basic",
        topic: str | None = None,
        mode: str = "interviewer",
        hint_policy: str = "on_request",
        timebox_minutes: int | None = None,
        include_pending: bool = False,
        reviewed_session_id: str | None = None,
        question_ids: list[str] | None = None,
        request_id: str,
    ) -> dict:
        """`question_ids` asks those questions (approved, of this kind) instead of picking."""
        if kind not in KINDS_FOR_SESSIONS:
            raise DomainError("invalid", f"Unknown interview kind: {kind}.")
        if level not in LEVELS:
            raise DomainError("invalid", f"Unknown level: {level}.")
        if mode not in MODES:
            raise DomainError("invalid", f"Unknown mode: {mode}.")
        if hint_policy not in HINT_POLICIES:
            raise DomainError("invalid", f"Unknown hint policy: {hint_policy}.")
        minutes = timebox_minutes or TIMEBOX[kind]
        if not 5 <= minutes <= 180:
            raise DomainError("invalid", "A timebox is 5 to 180 minutes.")
        if (mode == "retrospective") != (reviewed_session_id is not None):
            raise DomainError("invalid", "A retrospective looks back at one earlier session.")
        payload = {
            "workspace_id": workspace_id, "kind": kind, "level": level, "topic": topic,
            "mode": mode, "hint_policy": hint_policy, "timebox_minutes": minutes,
            "include_pending": include_pending, "reviewed_session_id": reviewed_session_id,
            "question_ids": question_ids,
        }  # fmt: skip
        if question_ids is not None and not 1 <= len(question_ids) <= 10:
            raise DomainError("invalid", "Choose 1 to 10 questions.")

        def mutation(conn: sqlite3.Connection) -> dict:
            if (
                conn.execute(
                    "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ?"
                    " AND archived_at IS NULL",
                    (workspace_id, ctx.owner_id),
                ).fetchone()
                is None
            ):
                raise DomainError("not_found", "That workspace was not found.")
            if reviewed_session_id is not None:
                _owned(conn, ctx, reviewed_session_id)
                questions = []
            elif question_ids is not None:
                allowed = {
                    q["id"] for q in self.bank.approved(ctx, kind, include_pending=include_pending)
                }
                if not set(question_ids) <= allowed:
                    raise DomainError(
                        "invalid", f"Choose approved {TITLES[kind]} questions from the bank."
                    )
                questions = list(dict.fromkeys(question_ids))
            else:
                questions = self._pick(conn, ctx, kind, level, topic, include_pending)
                if not questions:
                    raise DomainError(
                        "invalid",
                        f"No approved {TITLES[kind]} questions at this level yet. Import or add"
                        " some in the question bank first.",
                    )
            now = self.clock.now()
            session_id, thread_id = str(uuid.uuid4()), uuid.uuid4().hex
            title = f"{TITLES[kind]} interview" if mode != "retrospective" else "Retrospective"
            conn.execute(
                "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
                " VALUES (?, ?, ?, ?, 'interviewer', ?)",
                (thread_id, ctx.owner_id, workspace_id, title, stamp(now)),
            )
            conn.execute(
                "INSERT INTO interview_sessions (id, owner_id, workspace_id, thread_id, kind,"
                " topic, level, mode, hint_policy, include_pending, timebox_minutes, state,"
                " deadline_at, last_seen_at, question_ids_json, reviewed_session_id,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, ?, ?)",
                (
                    session_id, ctx.owner_id, workspace_id, thread_id, kind, topic, level, mode,
                    hint_policy, int(include_pending), minutes,
                    stamp(now + timedelta(minutes=minutes)), stamp(now), json.dumps(questions),
                    reviewed_session_id, stamp(now),
                ),
            )  # fmt: skip
            if questions:
                _event(conn, ctx, session_id, "question", stamp(now), question_id=questions[0])
            return _session_json(conn, _owned(conn, ctx, session_id), now)

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "interview.session.start", payload, mutation, self.clock
            )

    def _pick(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        kind: str,
        level: str,
        topic: str | None,
        include_pending: bool,
    ) -> list[str]:
        """Which questions to ask (whole-app plan R8): weak and fading ones first.

        Each question asked before has an FSRS memory from its scored reviews (the lowest
        undisputed score of a review: 1 again, 2 hard, 3 good, 4 easy); one asked but never
        scored counts as a hard answer on the day it was asked. The order is: questions
        whose chance of a good answer has fallen below 90% (lowest first), then questions
        never asked (bank order), then the rest (lowest chance first)."""
        candidates = self.bank.approved(
            ctx, kind, topic=topic, level=level, include_pending=include_pending
        )
        zone = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()[
            0
        ]
        chances = question_chances(conn, ctx, self.clock.local_date(zone), zone)

        def chance(question_id: str) -> float | None:
            return chances.get(question_id)

        scored = [(chance(q["id"]), i, q["id"]) for i, q in enumerate(candidates)]
        fading = sorted(c for c in scored if c[0] is not None and c[0] < fsrs.RETENTION)
        fresh = [c for c in scored if c[0] is None]
        rest = sorted(c for c in scored if c[0] is not None and c[0] >= fsrs.RETENTION)
        ordered = [c[2] for c in fading + fresh + rest]
        return ordered[: QUESTIONS[kind]]

    # Reading

    def get(self, ctx: OwnerContext, session_id: str) -> dict:
        self.expire(ctx, session_id)
        with self.db.read() as conn:
            return _session_json(conn, _owned(conn, ctx, session_id), self.clock.now())

    def for_thread(self, ctx: OwnerContext, thread_id: str) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT id FROM interview_sessions WHERE owner_id = ? AND thread_id = ?",
                (ctx.owner_id, thread_id),
            ).fetchone()
        return None if row is None else self.get(ctx, row["id"])

    def list(self, ctx: OwnerContext, workspace_id: str | None = None) -> list[dict]:
        sql = "SELECT id FROM interview_sessions WHERE owner_id = ?"
        args: list = [ctx.owner_id]
        if workspace_id is not None:
            sql += " AND workspace_id = ?"
            args.append(workspace_id)
        with self.db.read() as conn:
            ids = [row["id"] for row in conn.execute(sql + " ORDER BY created_at DESC", args)]
        return [self.get(ctx, session_id) for session_id in ids]

    # Owner actions

    def pause(self, ctx: OwnerContext, session_id: str, request_id: str) -> dict:
        def change(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> None:
            _require(row, "running", "Only a running interview can be paused.")
            left = max(0, int((_parse(row["deadline_at"]) - now).total_seconds()))
            conn.execute(
                "UPDATE interview_sessions SET state = 'paused', deadline_at = NULL,"
                " remaining_seconds = ? WHERE id = ?",
                (left, row["id"]),
            )
            _event(conn, ctx, row["id"], "pause", stamp(now))

        return self._act(ctx, session_id, "pause", request_id, change)

    def resume(self, ctx: OwnerContext, session_id: str, request_id: str) -> dict:
        def change(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> None:
            _require(row, "paused", "Only a paused interview can be resumed.")
            conn.execute(
                "UPDATE interview_sessions SET state = 'running', deadline_at = ?,"
                " remaining_seconds = NULL WHERE id = ?",
                (stamp(now + timedelta(seconds=row["remaining_seconds"] or 0)), row["id"]),
            )
            _event(conn, ctx, row["id"], "resume", stamp(now))

        return self._act(ctx, session_id, "resume", request_id, change)

    def next_question(self, ctx: OwnerContext, session_id: str, request_id: str) -> dict:
        def change(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> None:
            _require(row, "running", "The interview isn't running.")
            questions = json.loads(row["question_ids_json"])
            index = row["current_index"] + 1
            if index >= len(questions):
                _end(conn, ctx, row, now, "questions_done")
                return
            conn.execute(
                "UPDATE interview_sessions SET current_index = ? WHERE id = ?", (index, row["id"])
            )
            _event(conn, ctx, row["id"], "question", stamp(now), question_id=questions[index])

        return self._act(ctx, session_id, "next", request_id, change)

    def hint(self, ctx: OwnerContext, session_id: str, request_id: str) -> dict:
        """Record that a hint was asked for. The interviewer gives it in the next reply."""

        def change(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> None:
            _require(row, "running", "The interview isn't running.")
            if row["hint_policy"] == "none":
                raise DomainError("invalid", "Hints are off for this interview.")
            _event(conn, ctx, row["id"], "hint", stamp(now), question_id=_current(row))

        return self._act(ctx, session_id, "hint", request_id, change)

    def record(self, ctx: OwnerContext, session_id: str, kind: str, detail: str = "") -> None:
        """Clarifications and other help, as the interviewer notices them during a turn."""
        if kind not in ("clarification", "help"):
            raise DomainError("invalid", f"Unknown event: {kind}.")
        with self.db.write() as conn:
            row = _owned(conn, ctx, session_id)
            _event(conn, ctx, session_id, kind, stamp(self.clock.now()),
                   question_id=_current(row), detail=detail[:500])  # fmt: skip

    def switch_to_tutoring(self, ctx: OwnerContext, session_id: str, request_id: str) -> dict:
        """The timed interview stops here; the same thread carries on as tutoring."""

        def change(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> None:
            if row["state"] not in LIVE:
                raise DomainError("conflict", "This interview has already finished.")
            if conn.execute(
                "SELECT 1 FROM turns WHERE thread_id = ? AND state = 'running'", (row["thread_id"],)
            ).fetchone():
                raise DomainError(
                    "conflict", "A reply is still running. Wait or stop it before switching."
                )
            dsa = conn.execute(
                "SELECT * FROM dsa_sessions WHERE owner_id = ? AND interview_session_id = ?",
                (ctx.owner_id, session_id),
            ).fetchone()
            if dsa is not None and dsa["state"] != "active":
                raise DomainError("conflict", "This practice session has already finished.")
            conn.execute(
                "UPDATE interview_sessions SET state = 'switched_to_tutoring', deadline_at = NULL,"
                " remaining_seconds = NULL, end_reason = 'switched', ended_at = ? WHERE id = ?",
                (stamp(now), row["id"]),
            )
            role = "tutor"
            if dsa is not None:
                # Both domains share this database transaction: the existing thread becomes
                # DSA tutoring while the timed interview and all its evidence stay recorded.
                after = conn.execute(
                    "SELECT COALESCE(MAX(ordinal), 0) FROM messages WHERE thread_id = ?",
                    (row["thread_id"],),
                ).fetchone()[0]
                conn.execute(
                    "INSERT INTO dsa_events (owner_id, session_id, kind, step, detail, data_json, after_ordinal, at) VALUES (?, ?, 'back', 1, 'Continued as tutoring.', ?, ?, ?)",  # noqa: E501
                    (
                        ctx.owner_id,
                        dsa["id"],
                        json.dumps(
                            {
                                "transition": "interview_to_tutor",
                                "from_mode": dsa["mode"],
                                "from_style": dsa["style"],
                                "request_id": request_id,
                            }
                        ),
                        after,
                        stamp(now),
                    ),
                )
                conn.execute(
                    "UPDATE dsa_sessions SET mode = 'tutor', style = NULL, step = 1 WHERE id = ?",
                    (dsa["id"],),
                )
                role = "dsa_tutor"
            conn.execute("UPDATE threads SET role = ? WHERE id = ?", (role, row["thread_id"]))
            _event(conn, ctx, row["id"], "switch", stamp(now), question_id=_current(row))

        return self._act(ctx, session_id, "switch", request_id, change)

    def end(self, ctx: OwnerContext, session_id: str, request_id: str) -> dict:
        def change(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> None:
            if row["state"] not in LIVE:
                raise DomainError("conflict", "This interview has already finished.")
            _end(conn, ctx, row, now, "owner")

        return self._act(ctx, session_id, "end", request_id, change)

    # The clock

    def expire(self, ctx: OwnerContext, session_id: str | None = None) -> int:
        """End running sessions whose deadline has passed. Returns how many ended."""
        now = self.clock.now()
        sql = (
            "SELECT * FROM interview_sessions WHERE owner_id = ? AND state = 'running'"
            " AND deadline_at <= ?"
        )
        args: list = [ctx.owner_id, stamp(now)]
        if session_id is not None:
            sql += " AND id = ?"
            args.append(session_id)
        with self.db.write() as conn:
            rows = conn.execute(sql, args).fetchall()
            for row in rows:
                _end(conn, ctx, row, _parse(row["deadline_at"]), "timebox")
        return len(rows)

    def before_turn(self, ctx: OwnerContext, thread: dict) -> None:
        """Refuses a message to an interview that isn't running. Called before every turn."""
        if thread["role"] != "interviewer":
            return
        session = self.for_thread(ctx, thread["id"])
        if session is None:
            raise DomainError("invalid", "Start an interview from the Interview area.")
        if session["state"] == "paused":
            raise DomainError("conflict", "The interview is paused. Resume it to carry on.")
        if session["state"] != "running":
            message = (
                "Time's up: this interview has ended. Feedback is on its way."
                if session["end_reason"] == "timebox"
                else "This interview has ended."
            )
            raise DomainError("session_ended", message, details={"session_id": session["id"]})
        with self.db.write() as conn:
            conn.execute(
                "UPDATE interview_sessions SET last_seen_at = ? WHERE id = ?",
                (stamp(self.clock.now()), session["id"]),
            )

    def pause_interrupted(self) -> int:
        """At startup: sessions left running while the app was stopped are paused with the
        time they had at their last activity, so the downtime doesn't count."""
        with self.db.write() as conn:
            rows = conn.execute(
                "SELECT * FROM interview_sessions WHERE state = 'running'"
            ).fetchall()
            for row in rows:
                seen = _parse(row["last_seen_at"])
                left = max(0, int((_parse(row["deadline_at"]) - seen).total_seconds()))
                conn.execute(
                    "UPDATE interview_sessions SET state = 'paused', deadline_at = NULL,"
                    " remaining_seconds = ? WHERE id = ?",
                    (left, row["id"]),
                )
                ctx = OwnerContext(owner_id=row["owner_id"], auth_session_id="startup")
                _event(conn, ctx, row["id"], "pause", stamp(seen), detail="app stopped")
        return len(rows)

    def _act(self, ctx, session_id: str, name: str, request_id: str, change) -> dict:
        self.expire(ctx, session_id)

        def mutation(conn: sqlite3.Connection) -> dict:
            now = self.clock.now()
            row = _owned(conn, ctx, session_id)
            change(conn, row, now)
            conn.execute(
                "UPDATE interview_sessions SET last_seen_at = ? WHERE id = ?",
                (stamp(now), session_id),
            )
            return _session_json(conn, _owned(conn, ctx, session_id), now)

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                f"interview.session.{name}",
                {"id": session_id},
                mutation,
                self.clock,
            )


def tick_all(sessions: InterviewSessions) -> None:
    with sessions.db.read() as conn:
        owners = [row["owner_id"] for row in conn.execute(
            "SELECT DISTINCT owner_id FROM interview_sessions WHERE state = 'running'"
        )]  # fmt: skip
    for owner_id in owners:
        sessions.expire(OwnerContext(owner_id=owner_id, auth_session_id="worker:interviews"))


# Rows


def _owned(conn: sqlite3.Connection, ctx: OwnerContext, session_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM interview_sessions WHERE id = ? AND owner_id = ?",
        (session_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That interview was not found.")
    return row


def _require(row: sqlite3.Row, state: str, message: str) -> None:
    if row["state"] != state:
        raise DomainError("conflict", message)


def _current(row: sqlite3.Row) -> str | None:
    questions = json.loads(row["question_ids_json"])
    return questions[row["current_index"]] if row["current_index"] < len(questions) else None


def _end(conn, ctx: OwnerContext, row: sqlite3.Row, at: datetime, reason: str) -> None:
    conn.execute(
        "UPDATE interview_sessions SET state = 'ended', deadline_at = NULL,"
        " remaining_seconds = NULL, end_reason = ?, ended_at = ? WHERE id = ?",
        (reason, stamp(at), row["id"]),
    )
    _event(conn, ctx, row["id"], "end", stamp(at), question_id=_current(row), detail=reason)


def _event(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    session_id: str,
    kind: str,
    at: str,
    *,
    question_id: str | None = None,
    detail: str = "",
) -> None:
    # The thread's last message so far: feedback splits the transcript per question by it.
    conn.execute(
        "INSERT INTO interview_events (owner_id, session_id, kind, question_id, detail, at,"
        " after_ordinal) VALUES (?, ?, ?, ?, ?, ?, (SELECT COALESCE(MAX(m.ordinal), 0)"
        " FROM messages m JOIN interview_sessions s ON m.thread_id = s.thread_id"
        " WHERE s.id = ?))",
        (ctx.owner_id, session_id, kind, question_id, detail, at, session_id),
    )


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _session_json(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> dict:
    questions = json.loads(row["question_ids_json"])
    if row["state"] == "running":
        remaining = max(0, int((_parse(row["deadline_at"]) - now).total_seconds()))
    elif row["state"] == "paused":
        remaining = row["remaining_seconds"]
    else:
        remaining = 0
    events = [
        {"kind": e["kind"], "question_id": e["question_id"], "detail": e["detail"], "at": e["at"]}
        for e in conn.execute(
            "SELECT * FROM interview_events WHERE session_id = ? ORDER BY id", (row["id"],)
        )
    ]
    current = _current(row) if row["state"] in LIVE else None
    question = None
    if current is not None:
        found = conn.execute(
            "SELECT v.text FROM interview_questions q JOIN interview_question_versions v"
            " ON v.question_id = q.id AND v.version = q.current_version WHERE q.id = ?",
            (current,),
        ).fetchone()
        question = {"id": current, "text": found["text"] if found else ""}
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "thread_id": row["thread_id"],
        "kind": row["kind"],
        "topic": row["topic"],
        "level": row["level"],
        "mode": row["mode"],
        "hint_policy": row["hint_policy"],
        "timebox_minutes": row["timebox_minutes"],
        "state": row["state"],
        "deadline_at": row["deadline_at"],
        "remaining_seconds": remaining,
        "question_count": len(questions),
        "question_number": min(row["current_index"] + 1, len(questions)),
        "question": question,
        "hints_used": sum(1 for e in events if e["kind"] == "hint"),
        "events": events,
        "reviewed_session_id": row["reviewed_session_id"],
        "end_reason": row["end_reason"],
        "created_at": row["created_at"],
        "ended_at": row["ended_at"],
    }


def question_chances(
    conn: sqlite3.Connection, ctx: OwnerContext, today: date, zone: str
) -> dict[str, float]:
    """Each asked question's FSRS chance of a good answer today (whole-app plan R8): the
    lowest undisputed score of a review is its grade; asked but never scored is hard."""

    def day(at: str) -> date:
        return datetime.fromisoformat(at).astimezone(ZoneInfo(zone)).date()

    history: dict[str, list[tuple[date, int]]] = {}
    for r in conn.execute(
        "SELECT r.question_id, r.created_at, (SELECT MIN(sc.score) FROM interview_scores sc"
        " WHERE sc.review_id = r.id AND NOT EXISTS (SELECT 1 FROM disputes d"
        " WHERE d.owner_id = sc.owner_id AND d.target_kind = 'interview_score'"
        " AND d.target_id = sc.id)) AS lowest FROM interview_reviews r"
        " WHERE r.owner_id = ? ORDER BY r.created_at, r.rowid",
        (ctx.owner_id,),
    ):
        if r["lowest"] is not None:
            history.setdefault(r["question_id"], []).append((day(r["created_at"]), r["lowest"]))
    for r in conn.execute(
        "SELECT question_id, MIN(at) AS at FROM interview_events WHERE owner_id = ?"
        " AND kind = 'question' GROUP BY question_id",
        (ctx.owner_id,),
    ):
        history.setdefault(r["question_id"], [(day(r["at"]), fsrs.HARD)])
    out = {}
    for question_id, reviews in history.items():
        memory = fsrs.replay(reviews)
        if memory is not None:
            out[question_id] = memory.retrievability(today)
    return out
