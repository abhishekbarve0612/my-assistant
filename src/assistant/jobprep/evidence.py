"""How much of each skill the owner's own records show (scope review item 21).

Counted, not judged: notes and sources that mention it (reading), answers practised and
recall questions on it (practice), and interview scores for its kind. The level is a rough
guide, said plainly in `why`, never a prediction.
"""

from __future__ import annotations

import statistics

from assistant.core.contracts import OwnerContext

# Practice records (answers, recall questions) that count as solid for one skill.
STRONG_PRACTICE = 5
# An interview kind with at least this many scored sessions and this median is solid.
STRONG_SESSIONS, STRONG_MEDIAN = 2, 3


def for_skill(conn, ctx: OwnerContext, skill: dict) -> dict:
    words = [w.lower() for w in skill["keywords"]][:6]
    reading = _count(conn, ctx, "note_chunks", "text", words) + _count(
        conn, ctx, "source_chunks", "text", words
    )
    answers = _count(conn, ctx, "attempts", "prompt || ' ' || answer", words)
    recall = _count(conn, ctx, "recall_items", "question", words, " AND state = 'active'")
    interview = _interview(conn, ctx, skill["kind"])
    practice = answers + recall
    strong_interview = (
        interview is not None
        and interview["sessions"] >= STRONG_SESSIONS
        and interview["median"] >= STRONG_MEDIAN
    )
    if practice >= STRONG_PRACTICE or strong_interview:
        level = "strong"
    elif practice or reading or interview:
        level = "some"
    else:
        level = "none"
    return {
        "level": level,
        "reading": reading,
        "answers": answers,
        "recall": recall,
        "interview": interview,
        "why": _why(level, reading, answers, recall, interview),
    }


def _count(conn, ctx: OwnerContext, table: str, column: str, words: list[str], extra=""):
    if not words:
        return 0
    # Matched at the start of a word ("lock" finds "locks", not "block").
    text = f"(' ' || REPLACE(REPLACE(LOWER({column}), char(10), ' '), '(', ' '))"
    match = " OR ".join(f"{text} LIKE ?" for _ in words)
    return conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE owner_id = ?{extra} AND ({match})",
        (ctx.owner_id, *(f"% {w}%" for w in words)),
    ).fetchone()[0]


def _interview(conn, ctx: OwnerContext, kind: str) -> dict | None:
    rows = conn.execute(
        "SELECT session_id, score FROM interview_scores WHERE owner_id = ? AND kind = ?",
        (ctx.owner_id, kind),
    ).fetchall()
    if not rows:
        return None
    return {
        "sessions": len({r["session_id"] for r in rows}),
        "median": statistics.median(r["score"] for r in rows),
    }


def _why(level: str, reading: int, answers: int, recall: int, interview: dict | None) -> str:
    parts = []
    if reading:
        parts.append(f"{reading} passage{'s' if reading != 1 else ''} in your notes and sources")
    if answers:
        parts.append(f"{answers} answer{'s' if answers != 1 else ''} practised")
    if recall:
        parts.append(f"{recall} recall question{'s' if recall != 1 else ''}")
    if interview:
        parts.append(
            f"{interview['sessions']} scored interview{'s' if interview['sessions'] != 1 else ''}"
            f" of this kind (median {interview['median']:g} of 4)"
        )
    if not parts:
        return "Nothing on this in your records yet."
    text = "; ".join(parts) + "."
    return text[0].upper() + text[1:] if level != "none" else text
