"""Evidence-based look-backs (V3 task F2).

Alongside the weekly check-in, a longer look back over a period he chooses (every week, two
weeks or month, or never): misconceptions resolved and opened, recall results, interview
scores per dimension next to the period before, and plans that changed. Every figure carries
the records it was counted from, so each number can be opened and checked.

The wording only reports what happened. It never predicts a result, rates him, or says he
is "on track"; disputed interview scores are left out of averages and counted separately.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

CHOICES = (0, 7, 14, 30)
DEFAULT_EVERY = 30
KEEP = 12


class LookBacks:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def settings(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            return {"every_days": _every(conn, ctx)}

    def set_every(self, ctx: OwnerContext, every_days: int) -> dict:
        if every_days not in CHOICES:
            raise DomainError("invalid", "Choose every 7, 14 or 30 days, or never (0).")
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO lookback_settings (owner_id, every_days, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT (owner_id) DO UPDATE SET every_days = excluded.every_days,"
                " updated_at = excluded.updated_at",
                (ctx.owner_id, every_days, stamp(self.clock.now())),
            )
        return self.settings(ctx)

    def create(self, ctx: OwnerContext, days: int | None = None, origin: str = "owner") -> dict:
        """A look back over the last `days` local days, ending today."""
        with self.db.read() as conn:
            zone = _zone(conn, ctx)
            span = days or _every(conn, ctx) or DEFAULT_EVERY
            end = self.clock.local_date(zone)
            start = end - timedelta(days=span - 1)
            body = build(conn, ctx, zone, start, end)
        new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO lookbacks (id, owner_id, period_start, period_end, body_json, origin,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (new_id, ctx.owner_id, start.isoformat(), end.isoformat(), json.dumps(body),
                 origin, now),
            )  # fmt: skip
        return self.get(ctx, new_id)

    def due(self, ctx: OwnerContext) -> dict | None:
        """Make the scheduled look-back when one is due and there is something to report."""
        with self.db.read() as conn:
            every = _every(conn, ctx)
            if not every:
                return None
            last = conn.execute(
                "SELECT MAX(created_at) FROM lookbacks WHERE owner_id = ?", (ctx.owner_id,)
            ).fetchone()[0]
        if last and self.clock.now() - datetime.fromisoformat(last) < timedelta(days=every):
            return None
        made = self.create(ctx, every, "schedule")
        if not any(f["value"] for f in made["figures"]):
            with self.db.write() as conn:
                conn.execute("DELETE FROM lookbacks WHERE id = ?", (made["id"],))
            return None
        return made

    def get(self, ctx: OwnerContext, lookback_id: str) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM lookbacks WHERE id = ? AND owner_id = ?",
                (lookback_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise DomainError("not_found", "That look-back was not found.")
            return _json(row)

    def list(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM lookbacks WHERE owner_id = ? ORDER BY created_at DESC, rowid DESC"
                " LIMIT ?",
                (ctx.owner_id, KEEP),
            ).fetchall()
            return [_json(row) for row in rows]


def tick_all(service: LookBacks) -> None:
    with service.db.read() as conn:
        owners = [row["id"] for row in conn.execute("SELECT id FROM owners")]
    for owner_id in owners:
        service.due(OwnerContext(owner_id=owner_id, auth_session_id="worker:lookback"))


# Building one


def build(conn: sqlite3.Connection, ctx: OwnerContext, zone: str, start: date, end: date) -> dict:
    """The figures for local dates start..end, each with the records behind it."""
    lo, hi = _bounds(zone, start, end)
    span = (end - start).days + 1
    before_lo, _ = _bounds(zone, start - timedelta(days=span), start - timedelta(days=1))
    owner = ctx.owner_id
    figures = []

    resolved = conn.execute(
        "SELECT id, statement FROM misconceptions WHERE owner_id = ? AND state = 'resolved'"
        " AND resolved_at >= ? AND resolved_at < ? ORDER BY resolved_at",
        (owner, lo, hi),
    ).fetchall()
    figures.append(_figure(
        "misconceptions_resolved", "Mistakes marked fixed",
        [("misconception", r["id"], r["statement"]) for r in resolved],
    ))  # fmt: skip
    opened = conn.execute(
        "SELECT id, statement FROM misconceptions WHERE owner_id = ? AND opened_at >= ?"
        " AND opened_at < ? ORDER BY opened_at",
        (owner, lo, hi),
    ).fetchall()
    figures.append(_figure(
        "misconceptions_opened", "Mistakes you confirmed",
        [("misconception", r["id"], r["statement"]) for r in opened],
    ))  # fmt: skip

    reviews = conn.execute(
        "SELECT r.id, r.item_id, r.passed, i.question FROM recall_reviews r"
        " JOIN recall_items i ON i.id = r.item_id WHERE r.owner_id = ? AND r.reviewed_on >= ?"
        " AND r.reviewed_on <= ? ORDER BY r.reviewed_on, r.id",
        (owner, start.isoformat(), end.isoformat()),
    ).fetchall()
    figures.append(_figure(
        "recall_answered", "Recall questions answered",
        [("recall_review", str(r["id"]), r["question"]) for r in reviews],
    ))  # fmt: skip
    figures.append(_figure(
        "recall_remembered", "Recall answers you marked remembered",
        [("recall_review", str(r["id"]), r["question"]) for r in reviews if r["passed"]],
    ))  # fmt: skip

    figures += _interview(conn, owner, lo, hi, before_lo)

    finished = conn.execute(
        "SELECT a.id, a.title, t.to_state FROM action_transitions t"
        " JOIN actions a ON a.id = t.action_id WHERE t.owner_id = ? AND t.at >= ? AND t.at < ?"
        " AND t.to_state IN ('completed', 'dropped') ORDER BY t.at",
        (owner, lo, hi),
    ).fetchall()
    for state, label in (("completed", "Work completed"), ("dropped", "Work dropped")):
        figures.append(_figure(
            f"actions_{state}", label,
            [("action", r["id"], r["title"]) for r in finished if r["to_state"] == state],
        ))  # fmt: skip
    goals = conn.execute(
        "SELECT id, title, state FROM goals WHERE owner_id = ?"
        " AND state != 'active' AND updated_at >= ? AND updated_at < ? ORDER BY updated_at",
        (owner, lo, hi),
    ).fetchall()
    figures.append(_figure(
        "goals_changed", "Goals you paused, finished or dropped",
        [("goal", r["id"], f"{r['title']} ({r['state']})") for r in goals],
    ))  # fmt: skip
    decisions = conn.execute(
        "SELECT id, question FROM decisions WHERE owner_id = ? AND reviewed_at >= ?"
        " AND reviewed_at < ? ORDER BY reviewed_at",
        (owner, lo, hi),
    ).fetchall()
    figures.append(_figure(
        "decisions_reviewed", "Decisions you looked back on",
        [("decision", r["id"], r["question"]) for r in decisions],
    ))  # fmt: skip
    workshops = conn.execute(
        "SELECT id, title FROM workshops WHERE owner_id = ? AND finished_at >= ?"
        " AND finished_at < ? ORDER BY finished_at",
        (owner, lo, hi),
    ).fetchall()
    figures.append(_figure(
        "workshops_finished", "Workshops finished",
        [("workshop", r["id"], r["title"]) for r in workshops],
    ))  # fmt: skip
    return {"figures": figures}


def _interview(
    conn: sqlite3.Connection, owner: str, lo: str, hi: str, before_lo: str
) -> list[dict]:
    """Average score per dimension, next to the period before. Disputed scores are left out."""
    rows = conn.execute(
        "SELECT s.id, s.dimension, s.score, s.created_at, EXISTS (SELECT 1 FROM disputes d"
        " WHERE d.owner_id = s.owner_id AND d.target_kind = 'interview_score'"
        " AND d.target_id = s.id) AS disputed FROM interview_scores s"
        " WHERE s.owner_id = ? AND s.created_at >= ? AND s.created_at < ? ORDER BY s.created_at",
        (owner, before_lo, hi),
    ).fetchall()
    figures = []
    for dimension in sorted({r["dimension"] for r in rows if r["created_at"] >= lo}):
        now = [r for r in rows if r["dimension"] == dimension and r["created_at"] >= lo]
        then = [r for r in rows if r["dimension"] == dimension and r["created_at"] < lo]
        counted = [r for r in now if not r["disputed"]]
        earlier = [r for r in then if not r["disputed"]]
        average = round(sum(r["score"] for r in counted) / len(counted), 1) if counted else None
        previous = round(sum(r["score"] for r in earlier) / len(earlier), 1) if earlier else None
        label = f"Interview: {dimension.replace('_', ' ')}, average of 4"
        figure = _figure(
            f"interview_{dimension}", label,
            [("interview_score", r["id"], f"Scored {r['score']} of 4") for r in counted],
        )  # fmt: skip
        figure.update(
            value=average,
            previous=previous,
            disputed=sum(1 for r in now if r["disputed"]),
            evidence="Scored by a review that quotes your answers",
        )
        figures.append(figure)
    return figures


def _figure(key: str, label: str, records: list[tuple[str, str, str]]) -> dict:
    return {
        "key": key,
        "label": label,
        "value": len(records),
        "records": [{"kind": kind, "id": id_, "label": text} for kind, id_, text in records],
    }


def _bounds(zone: str, start: date, end: date) -> tuple[str, str]:
    tz = ZoneInfo(zone)
    lo = datetime.combine(start, time(0), tz)
    hi = datetime.combine(end + timedelta(days=1), time(0), tz)
    return stamp(lo), stamp(hi)


def _zone(conn: sqlite3.Connection, ctx: OwnerContext) -> str:
    return conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()[
        "timezone"
    ]


def _every(conn: sqlite3.Connection, ctx: OwnerContext) -> int:
    row = conn.execute(
        "SELECT every_days FROM lookback_settings WHERE owner_id = ?", (ctx.owner_id,)
    ).fetchone()
    return row["every_days"] if row else DEFAULT_EVERY


def _json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "period_start": row["period_start"],
        "period_end": row["period_end"],
        "origin": row["origin"],
        "created_at": row["created_at"],
        **json.loads(row["body_json"]),
    }
