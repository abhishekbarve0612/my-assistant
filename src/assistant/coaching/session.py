"""Today's session (whole-app plan R5): one planned sitting instead of separate cards.

The session is planned once a day per workspace from what is already recorded, by fixed
rules, with nothing generated:

    warm up   due recall questions, weakest first (lowest FSRS chance), interleaved across
              map topics so two questions on one topic don't sit together; sized to about
              a quarter of the minutes at 90 seconds a question, 3 to 10 of them
    learn     the active map's next-up topic, opened in Learn mode (maps/learn.py)
    practice  one item: a DSA re-solve that is due, else the interview question fading
              most, else a lab linked to the learn topic, else today's debrief main task
    close     a line on how it went, kept with the session

Parts with nothing to offer are left out. He moves through the parts in order and can close
the session at any point; a closed session stays closed for the day.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date

from assistant.continuity.scope import clean_text, not_found, owner_today
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.learning import fsrs
from assistant.learning.recall import memory_of

DEFAULT_MINUTES = 30
MIN_MINUTES, MAX_MINUTES = 10, 180
SECONDS_PER_QUESTION = 90
WARM_UP_SHARE = 0.25
WARM_UP_MIN, WARM_UP_MAX = 3, 10
LEARN_SHARE = 0.45
PRACTICE_MINUTES = {"dsa_revisit": 25, "interview_question": 10, "lab": 10, "task": 15}


class DailySessions:
    def __init__(self, db: Database, clock: Clock, maps=None, debriefs=None) -> None:
        self.db = db
        self.clock = clock
        self.maps = maps
        self.debriefs = debriefs

    def today(
        self, ctx: OwnerContext, workspace_id: str | None = None, minutes: int | None = None
    ) -> dict:
        """Today's session for the workspace (the one with an active map when none is given),
        planned on first sight. A new length re-plans it until it has started."""
        if minutes is not None and not MIN_MINUTES <= minutes <= MAX_MINUTES:
            raise DomainError("invalid", f"A session is {MIN_MINUTES} to {MAX_MINUTES} minutes.")
        with self.db.read() as conn:
            workspace_id = workspace_id or _default_workspace(conn, ctx)
            if workspace_id is None:
                raise DomainError("not_found", "Make a workspace first.")
            day = owner_today(conn, ctx, self.clock)
            row = _for_day(conn, ctx, workspace_id, day)
        if row is not None and (minutes is None or row["state"] != "planned"
                                or minutes == row["minutes"]):  # fmt: skip
            return self._json(row)
        minutes = minutes or (row["minutes"] if row is not None else DEFAULT_MINUTES)
        plan = self.plan(ctx, workspace_id, minutes, day)
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO daily_sessions (id, owner_id, workspace_id, day, minutes, plan_json,"
                " state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'planned', ?, ?)"
                " ON CONFLICT (owner_id, workspace_id, day) DO UPDATE SET"
                " minutes = excluded.minutes, plan_json = excluded.plan_json,"
                " updated_at = excluded.updated_at"
                " WHERE daily_sessions.state = 'planned'",
                (uuid.uuid4().hex, ctx.owner_id, workspace_id, day.isoformat(), minutes,
                 json.dumps(plan), now, now),
            )  # fmt: skip
            return self._json(_for_day(conn, ctx, workspace_id, day))

    def plan(self, ctx: OwnerContext, workspace_id: str, minutes: int, day: date) -> list[dict]:
        parts: list[dict] = []
        learn_node = None
        with self.db.read() as conn:
            warm = warm_up(conn, ctx, workspace_id, day, minutes)
        if warm:
            parts.append(
                {"kind": "warm_up", "title": f"Warm up: {len(warm)} recall questions",
                 "minutes": max(1, round(len(warm) * SECONDS_PER_QUESTION / 60)), "items": warm}
            )  # fmt: skip
        if self.maps is not None:
            for m in self.maps.active(ctx, workspace_id):
                if m["next"]:
                    learn_node = self.maps.node(ctx, m["next"]["id"])
                    parts.append(
                        {"kind": "learn", "title": f"Learn: {learn_node['title']}",
                         "minutes": max(5, round(minutes * LEARN_SHARE)),
                         "node_id": learn_node["id"], "map_title": m["title"],
                         "why": m["next"]["why"]}
                    )  # fmt: skip
                    break
        with self.db.read() as conn:
            item = self._practice(conn, ctx, workspace_id, day, learn_node)
        if item is not None:
            parts.append(item)
        parts.append({"kind": "close", "title": "Close: one line on how it went", "minutes": 1})
        return parts

    def _practice(self, conn, ctx, workspace_id, day, learn_node) -> dict | None:
        from assistant.dsa.sessions import revisits_due

        due = [r for r in revisits_due(conn, ctx, day, limit=5)
               if r["workspace_id"] == workspace_id] or revisits_due(conn, ctx, day)  # fmt: skip
        if due:
            r = due[0]
            return {"kind": "dsa_revisit", "title": f"Re-solve {r['label']}",
                    "minutes": PRACTICE_MINUTES["dsa_revisit"], "problem_id": r["problem_id"],
                    "revisit_id": r["id"], "text": r["text"]}  # fmt: skip
        fading = fading_question(conn, ctx, day)
        if fading is not None:
            return {"kind": "interview_question", "title": "Answer one interview question again",
                    "minutes": PRACTICE_MINUTES["interview_question"], **fading}  # fmt: skip
        labs = (learn_node or {}).get("labs") or []
        if labs:
            from assistant.labs.catalog import LABS

            title = LABS[labs[0]].title if labs[0] in LABS else labs[0]
            return {"kind": "lab", "title": f"Lab: {title} (predict first, then run it)",
                    "minutes": PRACTICE_MINUTES["lab"], "lab_id": labs[0]}  # fmt: skip
        if self.debriefs is not None:
            debrief = self.debriefs.today(ctx)
            tasks = [t for t in (debrief or {}).get("tasks", []) if t.get("state") != "not_now"]
            if tasks:
                return {"kind": "task", "title": tasks[0]["title"],
                        "minutes": tasks[0].get("minutes") or PRACTICE_MINUTES["task"],
                        "task_key": tasks[0]["key"]}  # fmt: skip
        return None

    def start(self, ctx: OwnerContext, session_id: str) -> dict:
        return self._move(ctx, session_id, "start")

    def step(self, ctx: OwnerContext, session_id: str, done: int) -> dict:
        """Finish part `done`, which must be the current one; the next becomes current."""
        return self._move(ctx, session_id, "step", done=done)

    def close(self, ctx: OwnerContext, session_id: str, note: str = "") -> dict:
        return self._move(ctx, session_id, "close", note=note)

    def _move(self, ctx, session_id: str, what: str, done: int = 0, note: str = "") -> dict:
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT * FROM daily_sessions WHERE id = ? AND owner_id = ?",
                (session_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("session")
            parts = json.loads(row["plan_json"])
            if row["state"] == "closed":
                raise DomainError("invalid", "Today's session is already closed.")
            if what == "start":
                conn.execute(
                    "UPDATE daily_sessions SET state = 'active', updated_at = ? WHERE id = ?",
                    (now, session_id),
                )
            elif what == "step":
                if row["state"] != "active":
                    raise DomainError("invalid", "Start the session first.")
                if done != row["step"]:
                    raise DomainError(
                        "invalid", "That isn't the part you're on.", details={"step": row["step"]}
                    )
                conn.execute(
                    "UPDATE daily_sessions SET step = ?, updated_at = ? WHERE id = ?",
                    (min(done + 1, len(parts) - 1), now, session_id),
                )
            else:
                note = clean_text(note or "", "The note", 1000, required=False)
                conn.execute(
                    "UPDATE daily_sessions SET state = 'closed', note = ?, closed_at = ?,"
                    " updated_at = ? WHERE id = ?",
                    (note, now, now, session_id),
                )
            row = conn.execute(
                "SELECT * FROM daily_sessions WHERE id = ?", (session_id,)
            ).fetchone()
        return self._json(row)

    def _json(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "day": row["day"],
            "minutes": row["minutes"],
            "parts": json.loads(row["plan_json"]),
            "step": row["step"],
            "state": row["state"],
            "note": row["note"],
            "closed_at": row["closed_at"],
        }


def warm_up(
    conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, day: date, minutes: int
) -> list[dict]:
    """Due recall questions, weakest first, interleaved across map topics."""
    budget = round(minutes * WARM_UP_SHARE * 60 / SECONDS_PER_QUESTION)
    count = max(WARM_UP_MIN, min(WARM_UP_MAX, budget))
    rows = conn.execute(
        "SELECT r.id, r.question, (SELECT n.title FROM map_links l JOIN map_nodes n"
        " ON n.id = l.node_id JOIN learning_maps m ON m.id = n.map_id WHERE l.owner_id = r.owner_id"
        " AND l.target_kind = 'recall_item' AND l.target_id = r.id AND m.state = 'active'"
        " LIMIT 1) AS topic FROM recall_items r WHERE r.owner_id = ? AND r.workspace_id = ?"
        " AND r.state = 'active' AND r.due_on <= ? ORDER BY r.due_on, r.created_at, r.rowid",
        (ctx.owner_id, workspace_id, day.isoformat()),
    ).fetchall()
    scored = []
    for i, r in enumerate(rows):
        memory = memory_of(conn, r["id"])
        chance = memory.retrievability(day) if memory is not None else None
        # Never-reviewed questions sit after the weak ones but before the strong.
        scored.append((fsrs.RETENTION if chance is None else chance, i, r, chance))
    scored.sort(key=lambda s: s[:2])
    return [
        {"recall_id": r["id"], "question": r["question"], "topic": r["topic"],
         "chance": None if chance is None else fsrs.percent(chance)}
        for _, _, r, chance in interleave(scored, lambda s: s[2]["topic"])[:count]
    ]  # fmt: skip


def interleave(items: list, topic) -> list:
    """Keep the order, but never put two items on the same topic side by side when another
    topic could go between them (items without a topic never clash)."""
    left = list(items)
    out: list = []
    while left:
        last = topic(out[-1]) if out else None
        pick = next((x for x in left if topic(x) is None or topic(x) != last), left[0])
        left.remove(pick)
        out.append(pick)
    return out


def fading_question(conn: sqlite3.Connection, ctx: OwnerContext, day: date) -> dict | None:
    from assistant.interview.sessions import question_chances

    zone = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()[0]
    chances = question_chances(conn, ctx, day, zone)
    for question_id, chance in sorted(chances.items(), key=lambda c: c[1]):
        if chance >= fsrs.RETENTION:
            return None
        row = conn.execute(
            "SELECT q.kind, v.text FROM interview_questions q JOIN interview_question_versions v"
            " ON v.question_id = q.id AND v.version = q.current_version"
            " WHERE q.id = ? AND q.owner_id = ? AND q.state = 'approved'",
            (question_id, ctx.owner_id),
        ).fetchone()
        if row is not None:
            return {"question_id": question_id, "question_kind": row["kind"], "text": row["text"],
                    "chance": fsrs.percent(chance)}  # fmt: skip
    return None


def _default_workspace(conn: sqlite3.Connection, ctx: OwnerContext) -> str | None:
    row = conn.execute(
        "SELECT m.workspace_id FROM learning_maps m JOIN workspaces w ON w.id = m.workspace_id"
        " WHERE m.owner_id = ? AND m.state = 'active' AND w.archived_at IS NULL"
        " ORDER BY m.updated_at DESC LIMIT 1",
        (ctx.owner_id,),
    ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT id AS workspace_id FROM workspaces WHERE owner_id = ? AND personal = 0"
            " AND archived_at IS NULL ORDER BY created_at DESC LIMIT 1",
            (ctx.owner_id,),
        ).fetchone()
    return row["workspace_id"] if row else None


def _for_day(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, day: date):
    return conn.execute(
        "SELECT * FROM daily_sessions WHERE owner_id = ? AND workspace_id = ? AND day = ?",
        (ctx.owner_id, workspace_id, day.isoformat()),
    ).fetchone()
