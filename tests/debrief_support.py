"""Seeding for debrief tests: feedback records written straight into each mode's tables, as
the modes themselves would leave them."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from assistant.coaching.daily import DailyPlanner
from assistant.core.clock import stamp

# The conftest clock: 2026-10-22 04:30 UTC, 10:00 in Asia/Kolkata. "Yesterday" is the 21st.
TODAY = datetime(2026, 10, 22, 4, 30, tzinfo=UTC)


def at(days_ago: float, hour: int = 8) -> str:
    """A UTC stamp `days_ago` local days back, at `hour` UTC (13:30 in Kolkata for 8)."""
    day = TODAY.replace(hour=hour, minute=0) - timedelta(days=days_ago)
    return stamp(day)


def new_id() -> str:
    return uuid.uuid4().hex


class Minutes:
    def __init__(self, minutes: int | None) -> None:
        self.minutes = minutes

    def minutes_for(self, ctx, weekday: int) -> int | None:
        return self.minutes


def planner(db, clock, minutes: int | None = 60) -> DailyPlanner:
    return DailyPlanner(db, clock, availability=Minutes(minutes))


def thread(conn, owner: str, workspace: str, role: str = "tutor") -> str:
    tid = new_id()
    conn.execute(
        "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
        " VALUES (?, ?, ?, 't', ?, ?)",
        (tid, owner, workspace, role, at(30)),
    )
    return tid


def goal(conn, owner: str, workspace: str, title: str = "Interview prep") -> str:
    gid = new_id()
    conn.execute(
        "INSERT INTO goals (id, owner_id, workspace_id, title, personal, state, revision,"
        " created_at, updated_at) VALUES (?, ?, ?, ?, 0, 'active', 'r1', ?, ?)",
        (gid, owner, workspace, title, at(30), at(30)),
    )
    return gid


def problem(conn, owner: str, number: int, title: str, tags=("Array",), difficulty="Easy"):
    pid = new_id()
    conn.execute(
        "INSERT INTO dsa_problems (id, owner_id, origin, number, slug, title, difficulty,"
        " statement, tags_json, created_at, updated_at)"
        " VALUES (?, ?, 'leetcode', ?, ?, ?, ?, 'statement', ?, ?, ?)",
        (pid, owner, number, title.lower().replace(" ", "-"), title, difficulty,
         json.dumps(list(tags)), at(30), at(30)),
    )  # fmt: skip
    return pid


def dsa_session(
    conn, owner: str, workspace: str, problem_id: str, ended: str, events: list[tuple],
    mode: str = "interview",
) -> str:  # fmt: skip
    """events: (kind, category, detail, data, step)."""
    sid = new_id()
    conn.execute(
        "INSERT INTO dsa_sessions (id, owner_id, workspace_id, thread_id, problem_id, mode,"
        " style, guidance, language, state, created_at, ended_at)"
        " VALUES (?, ?, ?, ?, ?, ?, 'live', 'ask_first', 'java', 'ended', ?, ?)",
        (sid, owner, workspace, thread(conn, owner, workspace, "dsa_tutor"), problem_id, mode,
         ended, ended),
    )  # fmt: skip
    for kind, category, detail, data, step in events:
        conn.execute(
            "INSERT INTO dsa_events (owner_id, session_id, kind, step, category, detail,"
            " data_json, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (owner, sid, kind, step, category, detail, json.dumps(data), ended),
        )
    return sid


def flag(category: str, quote: str = "", note: str = "noted") -> tuple:
    return ("flag", category, note, {"quote": quote, "shown": True}, 3)


def check(aspect: str, verdict: str, quote: str, note: str = "checked") -> tuple:
    return ("check", aspect, note, {"verdict": verdict, "quote": quote}, 9)


def verdict(value: str = "accepted") -> tuple:
    return ("verdict", value, "", {"failing_input": ""}, 7)


def hint(ladder: str, rung: str) -> tuple:
    return ("hint", f"{ladder}:{rung}", "", {}, 6)


def interview_score(
    conn, owner: str, workspace: str, created: str, dimension: str, score: int, quote: str,
    kind: str = "java_spring", topic: str | None = "Collections", question: str = "How does a"
    " HashMap resize?", question_id: str | None = None,
) -> tuple[str, str]:  # fmt: skip
    """Returns (score id, question id)."""
    qid = question_id or new_id()
    if question_id is None:
        conn.execute(
            "INSERT INTO interview_questions (id, owner_id, kind, topic, level, state,"
            " current_version, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 'basic', 'approved', 1, ?, ?)",
            (qid, owner, kind, topic or "", created, created),
        )
        conn.execute(
            "INSERT INTO interview_question_versions (question_id, version, text, normalized,"
            " origin, state, created_at) VALUES (?, 1, ?, ?, 'manual', 'approved', ?)",
            (qid, question, question.lower(), created),
        )
    session = new_id()
    conn.execute(
        "INSERT INTO interview_sessions (id, owner_id, workspace_id, thread_id, kind, topic,"
        " level, mode, hint_policy, timebox_minutes, state, last_seen_at, question_ids_json,"
        " created_at, ended_at) VALUES (?, ?, ?, ?, ?, ?, 'basic', 'interviewer', 'none', 30,"
        " 'ended', ?, ?, ?, ?)",
        (session, owner, workspace, thread(conn, owner, workspace, "interviewer"), kind, topic,
         created, json.dumps([qid]), created, created),
    )  # fmt: skip
    review = new_id()
    conn.execute(
        "INSERT INTO interview_reviews (id, owner_id, session_id, question_id, position, state,"
        " created_at, updated_at) VALUES (?, ?, ?, ?, 0, 'ready', ?, ?)",
        (review, owner, session, qid, created, created),
    )
    sid = new_id()
    conn.execute(
        "INSERT INTO interview_scores (id, owner_id, review_id, session_id, question_id, kind,"
        " topic, dimension, position, score, quote, quote_from, note, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 'answer', 'why', ?)",
        (sid, owner, review, session, qid, kind, topic, dimension, score, quote, created),
    )  # fmt: skip
    return sid, qid


def note_marks(conn, owner: str, workspace: str, created: str, marks: list[tuple]) -> list[str]:
    """marks: (kind, quote, message). Returns mark ids."""
    note = new_id()
    conn.execute(
        "INSERT INTO library_nodes (id, owner_id, workspace_id, kind, title, name_key, position,"
        " created_at, updated_at) VALUES (?, ?, ?, 'my_note', 'HashMap notes', ?, 0, ?, ?)",
        (note, owner, workspace, note, created, created),
    )
    revision = new_id()
    conn.execute(
        "INSERT INTO note_revisions (id, owner_id, note_id, number, title, format, blob_digest,"
        " size, author, created_at) VALUES (?, ?, ?, 1, 'HashMap notes', 'markdown', 'x', 1,"
        " 'owner', ?)",
        (revision, owner, note, created),
    )
    review = new_id()
    conn.execute(
        "INSERT INTO note_reviews (id, owner_id, workspace_id, note_id, note_revision, format,"
        " rubric, against_json, state, created_at) VALUES (?, ?, ?, ?, ?, 'markdown', 'r', '[]',"
        " 'ready', ?)",
        (review, owner, workspace, note, revision, created),
    )
    ids = []
    for i, (kind, quote, message) in enumerate(marks):
        mid = new_id()
        conn.execute(
            "INSERT INTO review_marks (id, owner_id, review_id, position, kind, start_at, end_at,"
            " quote, message) VALUES (?, ?, ?, ?, ?, 0, 1, ?, ?)",
            (mid, owner, review, i, kind, quote, message),
        )
        ids.append(mid)
    return ids


def misconception(
    conn, owner: str, workspace: str, statement: str, state: str = "open",
    opened: str | None = None, resolved: str | None = None, topic: str = "",
) -> str:  # fmt: skip
    mid = new_id()
    opened = opened or at(20)
    conn.execute(
        "INSERT INTO misconceptions (id, owner_id, workspace_id, statement, topic, state, origin,"
        " created_at, updated_at, opened_at, resolved_at) VALUES (?, ?, ?, ?, ?, ?, 'model', ?,"
        " ?, ?, ?)",
        (mid, owner, workspace, statement, topic, state, opened, resolved or opened, opened,
         resolved),
    )  # fmt: skip
    return mid


def link_score(conn, owner: str, misconception_id: str, score_id: str) -> None:
    conn.execute(
        "INSERT INTO misconception_evidence (owner_id, misconception_id, kind, score_id, quote,"
        " created_at) VALUES (?, ?, 'interview_score', ?, 'q', ?)",
        (owner, misconception_id, score_id, at(1)),
    )
