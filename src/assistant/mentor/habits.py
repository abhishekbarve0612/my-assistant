"""Deterministic cue/action experiments; a missed day never creates debt.

Changes are separate proposals tied to an accepted revision. Check-ins do not advance
that revision: separate same-day reports are retained as corrections/history, with no
completion-credit counter or implicit goal/action completion.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.continuity.profile import ProfileService
from assistant.continuity.scope import not_found, owner_today
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.mentor.habit_models import HabitInput, HabitReport
from assistant.mentor.service import WEEKDAYS, _in_quiet_hours, _validate_schedule, anchor_span
from assistant.reminders.scheduler import _quiet_bounds, _settings

TRANSITIONS = {
    "active": {"paused", "dropped", "completed"},
    "paused": {"active", "dropped", "completed"},
}


class HabitService:
    def __init__(self, db: Database, clock: Clock):
        self.db, self.clock = db, clock

    def _goal(self, conn, ctx, goal_id):
        row = conn.execute(
            "SELECT g.* FROM goals g JOIN workspaces w ON w.id=g.workspace_id "
            "WHERE g.id=? AND g.owner_id=? AND w.owner_id=? AND g.personal=1 "
            "AND w.personal=1 AND w.archived_at IS NULL",
            (goal_id, ctx.owner_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("personal goal")
        return row

    def _row(self, conn, ctx, experiment_id):
        row = conn.execute(
            "SELECT h.* FROM habit_experiments h JOIN workspaces w ON w.id=h.workspace_id "
            "JOIN goals g ON g.id=h.goal_id "
            "WHERE h.id=? AND h.owner_id=? AND w.owner_id=? AND w.personal=1 "
            "AND w.archived_at IS NULL AND g.owner_id=? AND g.personal=1",
            (experiment_id, ctx.owner_id, ctx.owner_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("habit experiment")
        return row

    @staticmethod
    def _revision(row, expected):
        if type(expected) is not int or expected != row["revision"]:
            raise DomainError(
                "revision_conflict", "This experiment changed. Reload before changing it."
            )

    def _json(self, conn, ctx, row):
        out = dict(row)
        out.pop("owner_id")
        out["personal"] = True
        reminder_json = out.pop("reminder_json")
        out["reminder"] = json.loads(reminder_json) if reminder_json else None
        out["audit"] = json.loads(out.pop("audit_json"))
        out.pop("signal_mark")
        checks = conn.execute(
            "SELECT * FROM habit_checkins WHERE experiment_id=? AND owner_id=? "
            "ORDER BY created_at,rowid",
            (row["id"], ctx.owner_id),
        ).fetchall()
        out["checkins"] = [self._check_json(c) for c in checks]
        out["support_state"], out["support_message"] = self._support(conn, ctx, row)
        return out

    def _support(self, conn, ctx, row, *, local_day: date | None = None):
        if row["state"] == "proposed":
            return "proposed", "Proposal awaiting your acceptance; no commitment."
        if row["state"] != "active":
            return row["state"], "Encouragement is paused unless this experiment is active."
        today = local_day or owner_today(conn, ctx, self.clock)
        signals = conn.execute(
            "SELECT rowid AS mark,* FROM wellbeing_signals WHERE owner_id=? "
            "AND (goal_id IS NULL OR goal_id=?)",
            (ctx.owner_id, row["goal_id"]),
        ).fetchall()
        if any(s["kind"] == "stop" and s["mark"] > row["signal_mark"] for s in signals):
            return (
                "stopped",
                "Support paused after your stop request. Resume explicitly when you want.",
            )
        recent = [
            s
            for s in signals
            if (today - timedelta(days=1)).isoformat() <= s["local_date"] <= today.isoformat()
        ]
        if any(s["kind"] in ("pain", "illness") for s in recent):
            return "rest", "Rest today. Looking after yourself counts. Nothing at all is fine too."
        if any(s["kind"] == "tired" for s in recent):
            return "smaller", "The smaller version is enough; skipping is fine too."
        return "available", "Keep, change, shrink, pause, or drop: your choice."

    @staticmethod
    def _check_json(row):
        out = dict(row)
        out.pop("owner_id")
        out["personal"] = out["self_report"] = True
        return out

    def get(self, ctx: OwnerContext, experiment_id: str) -> dict:
        with self.db.read() as conn:
            return self._json(conn, ctx, self._row(conn, ctx, experiment_id))

    def list(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT h.id FROM habit_experiments h JOIN workspaces w ON w.id=h.workspace_id "
                "JOIN goals g ON g.id=h.goal_id WHERE h.owner_id=? AND w.owner_id=? "
                "AND w.personal=1 AND w.archived_at IS NULL AND g.owner_id=? AND g.personal=1 "
                "ORDER BY h.created_at,h.rowid",
                (ctx.owner_id, ctx.owner_id, ctx.owner_id),
            ).fetchall()
            return [self._json(conn, ctx, self._row(conn, ctx, r["id"])) for r in rows]

    def propose(self, ctx: OwnerContext, input: HabitInput, request_id: str) -> dict:
        data = HabitInput.model_validate(input).model_dump(mode="json")
        if data["reminder"] is not None:
            schedule = {k: v for k, v in data["reminder"].items() if v is not None}
            _validate_schedule("custom", {"title": "Habit reminder", **schedule})

        def mutation(conn):
            goal = self._goal(conn, ctx, data["goal_id"])
            if data["base_id"]:
                base = self._row(conn, ctx, data["base_id"])
                self._revision(base, data["base_revision"])
                if base["state"] not in ("active", "paused") or base["goal_id"] != goal["id"]:
                    raise DomainError(
                        "invalid_state", "Changes need an accepted experiment for this goal."
                    )
            for table, key in [("personal_practices", "practice_id"), ("actions", "action_id")]:
                if data[key]:
                    linked = conn.execute(
                        f"SELECT * FROM {table} WHERE id=? AND owner_id=? AND goal_id=? "
                        "AND personal=1",
                        (data[key], ctx.owner_id, data["goal_id"]),
                    ).fetchone()
                    if linked is None or (
                        key == "action_id" and linked["workspace_id"] != goal["workspace_id"]
                    ):
                        raise not_found("linked personal practice or action")
            now = stamp(self.clock.now())
            experiment_id = uuid.uuid4().hex
            audit = [{"event": "proposed", "revision": 1, "request_id": request_id, "at": now}]
            fields = [
                "goal_id",
                "title",
                "cue",
                "action",
                "obstacle",
                "smaller_action",
                "review_on",
                "support_mode",
                "practice_id",
                "action_id",
                "base_id",
                "base_revision",
            ]
            conn.execute(
                "INSERT INTO habit_experiments (id,owner_id,workspace_id,"
                + ",".join(fields)
                + ",state,revision,reminder_json,audit_json,created_at,updated_at) VALUES ("
                + ",".join("?" for _ in range(21))
                + ")",
                (
                    experiment_id,
                    ctx.owner_id,
                    goal["workspace_id"],
                    *(data[f] for f in fields),
                    "proposed",
                    1,
                    json.dumps(data["reminder"]) if data["reminder"] else None,
                    json.dumps(audit),
                    now,
                    now,
                ),
            )
            return self._json(conn, ctx, self._row(conn, ctx, experiment_id))

        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "habit.propose", data, mutation, self.clock)

    def _change(
        self, conn, ctx, row, state, event, request_id, *, superseded_by=None, support_mark=None
    ):
        now = stamp(self.clock.now())
        revision = row["revision"] + 1
        audit = json.loads(row["audit_json"])
        audit.append({"event": event, "revision": revision, "request_id": request_id, "at": now})
        mark = row["signal_mark"] if support_mark is None else support_mark
        active_since = row["active_since"]
        if state == "active":
            # Content acceptance is not permission to restart stopped support.
            if event != "accepted":
                mark = conn.execute(
                    "SELECT coalesce(max(rowid),0) FROM wellbeing_signals WHERE owner_id=?",
                    (ctx.owner_id,),
                ).fetchone()[0]
            active_since = now
        conn.execute(
            "UPDATE habit_experiments SET state=?,revision=?,audit_json=?,updated_at=?,"
            "active_since=?,signal_mark=?,superseded_by=? WHERE id=? AND owner_id=?",
            (
                state,
                revision,
                json.dumps(audit),
                now,
                active_since,
                mark,
                superseded_by,
                row["id"],
                ctx.owner_id,
            ),
        )
        if state != "active":
            conn.execute(
                "UPDATE reminders SET state='withdrawn',updated_at=? WHERE owner_id=? "
                "AND target_kind='routine' AND target_id=? "
                "AND state IN ('scheduled','snoozed','held')",
                (now, ctx.owner_id, row["id"]),
            )
        return self._json(conn, ctx, self._row(conn, ctx, row["id"]))

    def decide(
        self,
        ctx: OwnerContext,
        experiment_id: str,
        decision: str,
        expected_revision: int,
        request_id: str,
    ) -> dict:
        if decision not in ("accept", "dismiss"):
            raise DomainError("invalid", "Choose accept or dismiss.")

        def mutation(conn):
            row = self._row(conn, ctx, experiment_id)
            self._revision(row, expected_revision)
            if row["state"] != "proposed":
                raise DomainError("invalid_state", "Only proposals can be accepted or dismissed.")
            accepted_state = "active"
            support_mark = None
            if decision == "accept" and row["base_id"]:
                base = self._row(conn, ctx, row["base_id"])
                self._revision(base, row["base_revision"])
                if base["state"] not in ("active", "paused"):
                    raise DomainError("invalid_state", "The accepted base is no longer available.")
                support_mark = base["signal_mark"]
                accepted_state = base["state"]
                self._change(
                    conn, ctx, base, "dropped", "superseded", request_id, superseded_by=row["id"]
                )
            return self._change(
                conn,
                ctx,
                row,
                accepted_state if decision == "accept" else "dismissed",
                "accepted" if decision == "accept" else "dismissed",
                request_id,
                support_mark=support_mark,
            )

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "habit.decide",
                {"id": experiment_id, "decision": decision, "expected_revision": expected_revision},
                mutation,
                self.clock,
            )

    def transition(
        self,
        ctx: OwnerContext,
        experiment_id: str,
        state: str,
        expected_revision: int,
        request_id: str,
    ) -> dict:
        def mutation(conn):
            row = self._row(conn, ctx, experiment_id)
            self._revision(row, expected_revision)
            resume_stopped = (
                row["state"] == state == "active" and self._support(conn, ctx, row)[0] == "stopped"
            )
            if state not in TRANSITIONS.get(row["state"], set()) and not resume_stopped:
                raise DomainError("invalid_state", "That experiment transition is not available.")
            return self._change(conn, ctx, row, state, state, request_id)

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "habit.transition",
                {"id": experiment_id, "state": state, "expected_revision": expected_revision},
                mutation,
                self.clock,
            )

    def check_in(
        self,
        ctx: OwnerContext,
        experiment_id: str,
        report: HabitReport,
        expected_revision: int,
        request_id: str,
    ) -> dict:
        data = HabitReport.model_validate(report).model_dump()

        def mutation(conn):
            row = self._row(conn, ctx, experiment_id)
            self._revision(row, expected_revision)
            if row["state"] != "active":
                raise DomainError("invalid_state", "Check in on an active accepted experiment.")
            check_id = uuid.uuid4().hex
            zone = conn.execute(
                "SELECT timezone FROM owners WHERE id=?", (ctx.owner_id,)
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO habit_checkins (id,owner_id,workspace_id,experiment_id,"
                "experiment_revision,outcome,note,local_date,timezone,request_id,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    check_id,
                    ctx.owner_id,
                    row["workspace_id"],
                    experiment_id,
                    row["revision"],
                    data["outcome"],
                    data["note"],
                    owner_today(conn, ctx, self.clock).isoformat(),
                    zone,
                    request_id,
                    stamp(self.clock.now()),
                ),
            )
            # A report in this feature is itself a care report. Commit the scoped signal
            # with the check-in/receipt so retries cannot duplicate it or miss suppression.
            note = data["note"] or ""
            patterns = {
                "stop": r"\b(stop|do not remind|don['’]?t remind|no more reminders)\b",
                "pain": r"\b(pain|hurts?|injur\w*)\b",
                "illness": r"\b(ill|unwell|sick|fever)\b",
                "tired": r"\b(tired|exhausted)\b",
            }
            for kind, pattern in patterns.items():
                if re.search(pattern, note, re.IGNORECASE):
                    conn.execute(
                        "INSERT INTO wellbeing_signals"
                        " (id,owner_id,kind,goal_id,note,local_date,created_at)"
                        " VALUES (?,?,?,?,?,?,?)",
                        (
                            uuid.uuid4().hex,
                            ctx.owner_id,
                            kind,
                            row["goal_id"],
                            note[:500],
                            owner_today(conn, ctx, self.clock).isoformat(),
                            stamp(self.clock.now()),
                        ),
                    )
            return self._check_json(
                conn.execute("SELECT * FROM habit_checkins WHERE id=?", (check_id,)).fetchone()
            )

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "habit.check_in",
                {"id": experiment_id, "report": data, "expected_revision": expected_revision},
                mutation,
                self.clock,
            )

    def pending_allowed(self, conn, ctx: OwnerContext, reminder, now: datetime) -> bool | None:
        """Recheck habit provenance even when a snooze retains yesterday's occurrence.

        None leaves other routine sources alone. The scheduler supplies its transaction
        so a current stop/care/pause is checked atomically with reminder reconciliation
        and with direct delivery.
        """
        if reminder["target_kind"] != "routine":
            return None
        row = conn.execute(
            "SELECT h.*,g.state AS goal_state,g.owner_id AS goal_owner,"
            "w.owner_id AS workspace_owner,w.personal AS workspace_personal,w.archived_at "
            "FROM habit_experiments h JOIN goals g ON g.id=h.goal_id "
            "JOIN workspaces w ON w.id=h.workspace_id WHERE h.id=? AND h.owner_id=?",
            (reminder["target_id"], ctx.owner_id),
        ).fetchone()
        if row is None:
            return None
        if (
            row["state"] != "active"
            or row["goal_state"] != "active"
            or row["goal_owner"] != ctx.owner_id
            or row["workspace_owner"] != ctx.owner_id
            or not row["workspace_personal"]
            or row["archived_at"] is not None
            or row["reminder_json"] is None
        ):
            return False
        zone = ZoneInfo(
            conn.execute("SELECT timezone FROM owners WHERE id=?", (ctx.owner_id,)).fetchone()[0]
        )
        support = self._support(conn, ctx, row, local_day=now.astimezone(zone).date())[0]
        return support not in ("stopped", "rest") and datetime.fromisoformat(
            reminder["original_due_at"]
        ) >= datetime.fromisoformat(row["active_since"])

    def occurrences(self, ctx: OwnerContext, local_date: str) -> list[dict]:
        """Explicit opted-in reminders, delegated to the existing scheduler for delivery.

        Suppress stop since last explicit activation, and the existing yesterday/today
        pain/illness window. Date/time filtering prevents resumed habits causing a burst.
        """
        day = date.fromisoformat(local_date)
        profile = ProfileService(self.db, self.clock).get(ctx)
        with self.db.read() as conn:
            zone = ZoneInfo(
                conn.execute("SELECT timezone FROM owners WHERE id=?", (ctx.owner_id,)).fetchone()[
                    0
                ]
            )
            quiet = _quiet_bounds(_settings(conn, ctx))
            rows = conn.execute(
                "SELECT h.* FROM habit_experiments h JOIN goals g ON g.id=h.goal_id "
                "JOIN workspaces w ON w.id=h.workspace_id WHERE h.owner_id=? AND h.state='active' "
                "AND h.reminder_json IS NOT NULL AND g.state='active' AND g.personal=1 "
                "AND w.personal=1 AND w.archived_at IS NULL",
                (ctx.owner_id,),
            ).fetchall()
            signals = conn.execute(
                "SELECT rowid AS mark,* FROM wellbeing_signals WHERE owner_id=?", (ctx.owner_id,)
            ).fetchall()
        result = []
        for row in rows:
            if any(
                (s["goal_id"] is None or s["goal_id"] == row["goal_id"])
                and (
                    (s["kind"] == "stop" and s["mark"] > row["signal_mark"])
                    or (
                        s["kind"] in ("pain", "illness")
                        and (day - timedelta(days=1)).isoformat() <= s["local_date"] <= local_date
                    )
                )
                for s in signals
            ):
                continue
            schedule = json.loads(row["reminder_json"])
            if WEEKDAYS[day.weekday()] not in schedule["days"]:
                continue
            value = schedule.get("at") or profile.routine.get(schedule.get("anchor"))
            span = anchor_span(value)
            if span is None or _in_quiet_hours(span[0], quiet):
                continue
            at = datetime.combine(day, span[0], zone)
            if at < datetime.fromisoformat(row["active_since"]):
                continue
            result.append(
                {
                    "id": row["id"],
                    "kind": "habit",
                    "title": row["title"],
                    "at": at,
                    "is_action": True,
                }
            )
        return result

    def context_block(self, ctx: OwnerContext) -> str:
        """Personal-only hook: the context packer must call this only in personal scope."""
        rows = [h for h in self.list(ctx) if h["state"] in ("active", "paused", "proposed")]
        if not rows:
            return ""
        lines = [
            "Personal habit experiments (outcomes are self-report; missed days create no debt):"
        ]
        for h in rows[-10:]:
            if h["support_state"] in ("stopped", "rest", "paused", "proposed"):
                lines.append(
                    f"- {h['title']} [{h['state']}, revision {h['revision']}]: "
                    f"{h['support_message']}"
                )
            else:
                action = h["smaller_action"] if h["support_state"] == "smaller" else h["action"]
                lines.append(
                    f"- {h['title']} [{h['state']}, revision {h['revision']}]: "
                    f"after {h['cue']}, {action}; smaller: {h['smaller_action']}."
                )
            mode = h["support_mode"]
            guidance = {
                "listen": "listen first; avoid unsolicited plans",
                "perspective": "offer perspective without prescribing a plan",
                "plan": "offer a small plan only with owner agreement",
            }[mode]
            lines.append(f"  Requested support: {mode}; {guidance}.")
            if h["support_state"] not in ("stopped", "rest", "paused", "proposed"):
                lines.append(f"  Owner-stated obstacle: {h['obstacle']}.")
                if h["review_on"]:
                    lines.append(
                        f"  Optional review on {h['review_on']}: ask before reviewing; "
                        "keep/change/shrink/pause/drop, without catch-up work."
                    )
            if h["checkins"]:
                c = h["checkins"][-1]
                lines.append(f"  Latest self-report {c['local_date']}: {c['outcome']}.")
                if c["note"]:
                    lines.append(f"  Owner's check-in note: {c['note']}")
        return "\n".join(lines)
