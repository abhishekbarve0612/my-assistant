"""The daily debrief: an expert reading of yesterday's practice, every morning.

Once a day, at the first tick after `write_after` (04:00 by default) in the owner's timezone,
a debrief is written for the day before, if that day had practice: what went well (each
quoting the record it came from), up to three findings (repeats, weak topics, things
slipping), one improvement, and today's focus: one main task and up to two small ones, put
into the day plan as suggestions. Accepted work keeps its place; nothing is added without
the owner's accept. A day with no practice gets no debrief, and no message.

Steps: the feedback log (evidence.py), the pattern check (patterns.py), tasks (tasks.py),
then words (writer.py): a template always, the model's version when a live model is set up
and its answer passes the checks.

The owner can also look over today so far (twice a day at most); that gives findings only,
no tasks. They can say a line is not right (the records behind it stop counting), set a task
aside, and tap too much, too soft or too harsh, which changes the settings.

A finding that has appeared in the last three morning debriefs with no new records since is
left out until something changes.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.coaching.daily import DailyPlanner
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService, owner_timezone
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.debrief import evidence, patterns, tasks, writer
from assistant.jobs.service import JobService
from assistant.reminders.models import parse_clock_time

log = logging.getLogger(__name__)

WRITE_JOB = "debrief.write"
TONES = ("gentle", "direct", "blunt")
DEFAULTS = {"enabled": True, "write_after": "04:00", "tone": "direct", "max_tasks": 3,
            "telegram": True}  # fmt: skip
OWNER_RUNS_PER_DAY = 2
REPEAT_LIMIT = 3
LOOKBACK_DAYS = 2 * patterns.WINDOW
FEEDBACK_KINDS = ("not_right", "not_now", "too_much", "too_soft", "too_harsh")


class Debriefs:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        jobs: JobService,
        planner: DailyPlanner | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs
        self.planner = planner or DailyPlanner(db, clock)

    # Settings

    def settings(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            return _settings(conn, ctx)

    def update_settings(self, ctx: OwnerContext, changes: dict) -> dict:
        current = self.settings(ctx)
        unknown = set(changes) - set(DEFAULTS)
        if unknown:
            raise DomainError("invalid", f"Unknown debrief setting: {sorted(unknown)[0]}.")
        merged = {**current, **changes}
        if not isinstance(merged["enabled"], bool) or not isinstance(merged["telegram"], bool):
            raise DomainError("invalid", "On and off settings are true or false.")
        if merged["tone"] not in TONES:
            raise DomainError("invalid", f"The tone is one of {', '.join(TONES)}.")
        if (
            not isinstance(merged["max_tasks"], int)
            or isinstance(merged["max_tasks"], bool)
            or not 1 <= merged["max_tasks"] <= tasks.MAX_TASKS
        ):
            raise DomainError("invalid", "A debrief gives one to three tasks.")
        merged["write_after"] = parse_clock_time(merged["write_after"], "write time").strftime(
            "%H:%M"
        )
        with self.db.write() as conn:
            _save_settings(conn, ctx, merged, self.clock)
        return self.settings(ctx)

    # Reading

    def today(self, ctx: OwnerContext) -> dict | None:
        """The latest debrief for today that he hasn't dismissed, or None."""
        with self.db.read() as conn:
            day = _today(conn, ctx, self.clock).isoformat()
            row = conn.execute(
                "SELECT * FROM debriefs WHERE owner_id = ? AND local_date = ?"
                " AND state IN ('writing', 'ready') ORDER BY revision DESC LIMIT 1",
                (ctx.owner_id, day),
            ).fetchone()
            return _json(conn, ctx, row) if row else None

    def get(self, ctx: OwnerContext, debrief_id: str) -> dict:
        with self.db.read() as conn:
            return _json(conn, ctx, _row(conn, ctx, debrief_id))

    def for_date(self, ctx: OwnerContext, local_date: str) -> list[dict]:
        _parse(local_date)
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM debriefs WHERE owner_id = ? AND local_date = ? ORDER BY revision",
                (ctx.owner_id, local_date),
            ).fetchall()
            return [_json(conn, ctx, r) for r in rows]

    def history(self, ctx: OwnerContext, limit: int = 30) -> list[dict]:
        return self._history(ctx, max(1, min(limit, 100)), None)

    def history_page(self, ctx: OwnerContext, limit: int = 30, before: str | None = None) -> dict:
        size = max(1, min(limit, 100))
        items = self._history(ctx, size + 1, before)
        return {
            "items": items[:size],
            "next_before": items[size - 1]["id"] if len(items) > size else None,
        }

    def _history(self, ctx, limit, before):
        with self.db.read() as conn:
            clause = ""
            params = [ctx.owner_id]
            if before:
                cursor = conn.execute(
                    "SELECT local_date, revision FROM debriefs WHERE owner_id = ? AND id = ? AND state IN ('ready', 'dismissed')",  # noqa: E501
                    (ctx.owner_id, before),
                ).fetchone()
                if cursor is None:
                    raise DomainError("not_found", "That history position is not available.")
                clause = " AND (local_date < ? OR (local_date = ? AND revision < ?))"
                params += [cursor["local_date"], cursor["local_date"], cursor["revision"]]
            rows = conn.execute(
                "SELECT * FROM debriefs WHERE owner_id = ? AND state IN ('ready', 'dismissed')"
                + clause
                + " ORDER BY local_date DESC, revision DESC LIMIT ?",
                (*params, limit),
            ).fetchall()
            return [_summary(r) for r in rows]

    def evidence(
        self,
        ctx: OwnerContext,
        days: int = 21,
        topic: str | None = None,
        polarity: str | None = None,
    ) -> list[dict]:
        if not 1 <= days <= evidence.WINDOW_DAYS:
            raise DomainError("invalid", f"Look back 1 to {evidence.WINDOW_DAYS} days.")
        if polarity not in (None, "mistake", "strength"):
            raise DomainError("invalid", "Polarity is mistake or strength.")
        with self.db.read() as conn:
            today = _today(conn, ctx, self.clock)
            entries = evidence.collect(conn, ctx, self.clock, today - timedelta(days=days - 1))
        if topic:
            entries = [e for e in entries if e["topic_key"] == evidence.topics.key(topic)]
        if polarity:
            entries = [e for e in entries if e["polarity"] == polarity]
        return list(reversed(entries))

    def resolve_evidence(self, ctx: OwnerContext, kind: str, record_id: str) -> dict:
        queries = {
            "interview_score": "SELECT created_at AS at FROM interview_scores WHERE owner_id = ? AND id = ?",  # noqa: E501
            "dsa_event": "SELECT s.ended_at AS at FROM dsa_events e JOIN dsa_sessions s ON s.id = e.session_id WHERE e.owner_id = ? AND e.id = ? AND s.state = 'ended'",  # noqa: E501
            "review_mark": "SELECT r.created_at AS at FROM review_marks m JOIN note_reviews r ON r.id = m.review_id WHERE m.owner_id = ? AND m.id = ?",  # noqa: E501
            "lab_run": "SELECT created_at AS at FROM lab_runs WHERE owner_id = ? AND id = ?",
        }
        if kind not in queries:
            raise DomainError("invalid", "This evidence kind does not support exact lookup.")
        with self.db.read() as conn:
            row = conn.execute(queries[kind], (ctx.owner_id, record_id)).fetchone()
            if row is not None and row["at"]:
                zone = owner_timezone(conn, ctx)
                day = datetime.fromisoformat(row["at"]).astimezone(ZoneInfo(zone)).date()
                # Reuse eligibility, learning scope, correction and dispute rules on just
                # the record's day. No broad history scan or unfiltered raw-row exposure.
                for entry in evidence.collect(conn, ctx, self.clock, day, day, zone):
                    if entry["ref"] == {"kind": kind, "id": record_id}:
                        return entry
        raise DomainError("not_found", "The cited evidence is not available.")

    # Writing

    def tick(self, ctx: OwnerContext) -> dict | None:
        """Queue this morning's debrief once its time has come. Returns the new record."""
        with self.db.read() as conn:
            config = _settings(conn, ctx)
            if not config["enabled"]:
                return None
            zone = owner_timezone(conn, ctx)
            local = self.clock.now().astimezone(ZoneInfo(zone))
            if local.time() < time.fromisoformat(config["write_after"]):
                return None
            day = local.date().isoformat()
            if conn.execute(
                "SELECT 1 FROM debriefs WHERE owner_id = ? AND local_date = ?"
                " AND origin = 'schedule'",
                (ctx.owner_id, day),
            ).fetchone():
                return None
            # A day with no practice gets no debrief at all: no record, no job, nothing to
            # dismiss. The session recap covers the days he did study.
            yesterday = local.date() - timedelta(days=1)
            if not evidence.collect(conn, ctx, self.clock, yesterday, yesterday, zone):
                return None
        covers = yesterday.isoformat()
        return self._start(ctx, day, covers, "schedule", config["tone"])

    def run_now(self, ctx: OwnerContext) -> dict:
        """Look over today so far: findings only, no tasks."""
        with self.db.read() as conn:
            config = _settings(conn, ctx)
            day = _today(conn, ctx, self.clock).isoformat()
            used = conn.execute(
                "SELECT COUNT(*) FROM debriefs WHERE owner_id = ? AND local_date = ?"
                " AND origin = 'owner'",
                (ctx.owner_id, day),
            ).fetchone()[0]
        if used >= OWNER_RUNS_PER_DAY:
            raise DomainError("too_many_attempts", "You've looked over today twice already.")
        return self._start(ctx, day, day, "owner", config["tone"])

    def _start(self, ctx: OwnerContext, day: str, covers: str, origin: str, tone: str) -> dict:
        new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
        with self.db.write() as conn:
            revision = conn.execute(
                "SELECT COALESCE(MAX(revision), 0) + 1 FROM debriefs WHERE owner_id = ?"
                " AND local_date = ?",
                (ctx.owner_id, day),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO debriefs (id, owner_id, local_date, covers_date, revision, origin,"
                " state, tone, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'writing', ?, ?, ?)",
                (new_id, ctx.owner_id, day, covers, revision, origin, tone, now, now),
            )
        job = self.jobs.enqueue(ctx, None, WRITE_JOB, {"id": new_id}, f"debrief:{new_id}")
        with self.db.write() as conn:
            conn.execute("UPDATE debriefs SET job_id = ? WHERE id = ?", (job.id, new_id))
        return self.get(ctx, new_id)

    def compose(self, ctx: OwnerContext, debrief_id: str) -> dict:
        """Everything but the model's words: the analysis, tasks and template draft."""
        with self.db.read() as conn:
            row = _row(conn, ctx, debrief_id)
            config = _settings(conn, ctx)
            zone = owner_timezone(conn, ctx)
            covers = date.fromisoformat(row["covers_date"])
            entries = evidence.collect(
                conn, ctx, self.clock, covers - timedelta(days=LOOKBACK_DAYS), covers, zone
            )
            analysis = patterns.analyse(conn, ctx, entries, covers)
            past = tasks.history(conn, ctx, row["local_date"])
            analysis["findings"] = _not_again(analysis["findings"], past)
            on_demand = row["origin"] == "owner"
            planned: list[dict] = []
            if not on_demand and analysis["entries"]:
                today = date.fromisoformat(row["local_date"])
                minutes = self.planner.availability.minutes_for(ctx, today.weekday())
                planned = tasks.plan(
                    conn, ctx, analysis, minutes=minutes, max_tasks=config["max_tasks"],
                    history=past, goals=_goals(conn, ctx),
                )  # fmt: skip
            counts = evidence.describe([e for e in entries if e["day"] == row["covers_date"]])
        draft = writer.template(analysis, planned, row["tone"], on_demand=on_demand)
        return {"row": dict(row), "analysis": analysis, "tasks": planned, "draft": draft,
                "counts": counts}  # fmt: skip

    def finish(
        self,
        ctx: OwnerContext,
        composed: dict,
        draft: dict,
        planned: list[dict],
        wording: str,
        reason: str | None = None,
    ) -> dict:
        """Store the debrief and place its tasks in today's plan."""
        row = composed["row"]
        if not composed["analysis"]["entries"]:
            with self.db.write() as conn:
                conn.execute(
                    "UPDATE debriefs SET state = 'skipped', reason = ?, counts_json = ?,"
                    " updated_at = ? WHERE id = ? AND state = 'writing'",
                    ("No practice that day.", json.dumps(composed["counts"]),
                     stamp(self.clock.now()), row["id"]),
                )  # fmt: skip
            return self.get(ctx, row["id"])
        placed = self._place(ctx, row, planned)
        with self.db.write() as conn:
            conn.execute(
                "UPDATE debriefs SET state = 'ready', wording = ?, counts_json = ?,"
                " went_well_json = ?, noticed_json = ?, better_json = ?, tasks_json = ?,"
                " note = ?, reason = ?, updated_at = ? WHERE id = ? AND state = 'writing'",
                (
                    wording, json.dumps(composed["counts"]), json.dumps(draft["went_well"]),
                    json.dumps(draft["noticed"]),
                    json.dumps(draft["better"]) if draft["better"] else None,
                    json.dumps(placed), draft["note"], reason, stamp(self.clock.now()), row["id"],
                ),
            )  # fmt: skip
        return self.get(ctx, row["id"])

    def _place(self, ctx: OwnerContext, row: dict, planned: list[dict]) -> list[dict]:
        """Each task into its workspace's plan for today, as a suggestion. A task with no
        active goal to serve, or that no longer fits the plan, stays on the card only."""
        by_workspace: dict[str, list[dict]] = {}
        for task in planned:
            if task.get("goal_id"):
                by_workspace.setdefault(task["workspace_id"], []).append(task)
        for workspace_id, group in by_workspace.items():
            drafts = [
                ActionDraft(
                    kind="suggestion",
                    goal_id=t["goal_id"],
                    title=t["title"],
                    reason=t["reason"],
                    minutes=t["minutes"],
                    finish_condition=t["finish_condition"],
                    smaller_version=t["smaller_version"],
                    smaller_minutes=t["smaller_minutes"],
                    origin_message_id=None,
                    refs=t["refs"],
                )  # fmt: skip
                for t in group
            ]
            started = stamp(self.clock.now())
            try:
                current = None
                try:
                    current = self.planner.get(ctx, workspace_id, row["local_date"])
                except DomainError as exc:
                    if exc.code != "not_found":
                        raise
                self.planner.save(
                    ctx, workspace_id, row["local_date"], None, drafts,
                    current.revision if current else None, f"debrief:{row['id']}:{workspace_id}",
                )  # fmt: skip
            except DomainError as exc:
                log.info("debrief tasks not placed: %s", exc.message)
                continue
            with self.db.read() as conn:
                made = {
                    r["title"]: r["id"]
                    for r in conn.execute(
                        "SELECT id, title FROM actions WHERE owner_id = ? AND workspace_id = ?"
                        " AND created_by = 'assistant' AND planned_on = ? AND created_at >= ?",
                        (ctx.owner_id, workspace_id, row["local_date"], started),
                    )
                }
            for t in group:
                t["action_id"] = made.get(t["title"])
        for t in planned:
            t["state"] = "planned" if t.get("action_id") else "card_only"
        return planned

    # The owner's changes

    def dismiss(self, ctx: OwnerContext, debrief_id: str) -> dict:
        with self.db.write() as conn:
            _row(conn, ctx, debrief_id)
            conn.execute(
                "UPDATE debriefs SET state = 'dismissed', updated_at = ? WHERE id = ?"
                " AND state = 'ready'",
                (stamp(self.clock.now()), debrief_id),
            )
        return self.get(ctx, debrief_id)

    def feedback(
        self, ctx: OwnerContext, debrief_id: str, kind: str, target: str | None = None
    ) -> dict:
        if kind not in FEEDBACK_KINDS:
            raise DomainError("invalid", f"Feedback is one of {', '.join(FEEDBACK_KINDS)}.")
        with self.db.read() as conn:
            row = _row(conn, ctx, debrief_id)
            config = _settings(conn, ctx)
        if row["state"] not in ("ready", "dismissed"):
            raise DomainError("invalid", "That debrief isn't written yet.")
        refs: list[dict] = []
        went_well = json.loads(row["went_well_json"])
        noticed = json.loads(row["noticed_json"])
        better = json.loads(row["better_json"]) if row["better_json"] else None
        planned = json.loads(row["tasks_json"])
        if kind == "not_right":
            line = _line(went_well, noticed, better, target)
            refs = line.get("refs") or ([line["ref"]] if line.get("ref") else [])
            went_well = [w for w in went_well if w.get("id") != target]
            noticed = [n for n in noticed if n.get("key") != target]
            if better and better.get("key") == target:
                better = None
        elif kind == "not_now":
            task = next((t for t in planned if t["key"] == target), None)
            if task is None:
                raise DomainError("not_found", "That task isn't on this debrief.")
            task["state"] = "not_now"
            self._drop_suggestion(ctx, task.get("action_id"))
        changes = {}
        if kind == "too_much":
            changes["max_tasks"] = max(1, config["max_tasks"] - 1)
        elif kind in ("too_soft", "too_harsh"):
            step = 1 if kind == "too_soft" else -1
            index = min(max(TONES.index(config["tone"]) + step, 0), len(TONES) - 1)
            changes["tone"] = TONES[index]
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO debrief_feedback (id, owner_id, debrief_id, kind, target, refs_json,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, ctx.owner_id, debrief_id, kind, target, json.dumps(refs),
                 stamp(self.clock.now())),
            )  # fmt: skip
            conn.execute(
                "UPDATE debriefs SET went_well_json = ?, noticed_json = ?, better_json = ?,"
                " tasks_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(went_well), json.dumps(noticed),
                 json.dumps(better) if better else None, json.dumps(planned),
                 stamp(self.clock.now()), debrief_id),
            )  # fmt: skip
            if changes:
                _save_settings(conn, ctx, {**config, **changes}, self.clock)
        return self.get(ctx, debrief_id)

    def _drop_suggestion(self, ctx: OwnerContext, action_id: str | None) -> None:
        if not action_id:
            return
        coaching = CoachingService(self.db, self.clock)
        try:
            action = coaching.get_action(ctx, action_id)
        except DomainError:
            return
        if action["state"] == "suggested":
            coaching.transition(
                ctx, action_id, "dropped", action["revision"], f"debrief-not-now:{action_id}"
            )


def tick_all(service: Debriefs) -> None:
    with service.db.read() as conn:
        owners = [row["id"] for row in conn.execute("SELECT id FROM owners")]
    for owner_id in owners:
        try:
            service.tick(OwnerContext(owner_id=owner_id, auth_session_id="worker:debrief"))
        except Exception:  # noqa: BLE001 - one owner's failure must not stop the others
            log.exception("debrief tick failed")


def telegram_lines(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock) -> list[str]:
    """Two lines for the Telegram morning message: the first strength and the main task."""
    config = _settings(conn, ctx)
    if not config["enabled"] or not config["telegram"]:
        return []
    day = _today(conn, ctx, clock).isoformat()
    row = conn.execute(
        "SELECT * FROM debriefs WHERE owner_id = ? AND local_date = ? AND origin = 'schedule'"
        " AND state = 'ready' ORDER BY revision DESC LIMIT 1",
        (ctx.owner_id, day),
    ).fetchone()
    if row is None:
        return []
    lines = []
    went_well = json.loads(row["went_well_json"])
    if went_well:
        lines.append(f"Went well: {went_well[0]['text']}")
    main = next((t for t in json.loads(row["tasks_json"]) if t.get("main")), None)
    if main and main["state"] != "not_now":
        lines.append(f"Today's focus: {main['title']}, {main['minutes']} min")
    return lines


# Helpers


def _not_again(findings: list[dict], past: list[dict]) -> list[dict]:
    """Drop a finding shown in the last three morning debriefs with nothing new since."""
    if len(past) < REPEAT_LIMIT:
        return findings
    recent = past[:REPEAT_LIMIT]
    kept = []
    for f in findings:
        shown = all(f["key"] in d["noticed"] for d in recent)
        if shown and (f.get("latest") or "") < recent[-1]["created_at"]:
            continue
        kept.append(f)
    return kept


def _goals(conn: sqlite3.Connection, ctx: OwnerContext) -> dict[str, str]:
    """The goal a debrief task serves in each workspace: its most recently updated active,
    non-personal goal."""
    goals: dict[str, str] = {}
    for r in conn.execute(
        "SELECT g.id, g.workspace_id FROM goals g JOIN workspaces w ON w.id = g.workspace_id"
        " WHERE g.owner_id = ? AND g.state = 'active' AND g.personal = 0 AND w.personal = 0"
        " AND w.archived_at IS NULL ORDER BY g.updated_at DESC, g.rowid DESC",
        (ctx.owner_id,),
    ):
        goals.setdefault(r["workspace_id"], r["id"])
    return goals


def _line(went_well: list[dict], noticed: list[dict], better: dict | None, target) -> dict:
    for w in went_well:
        if w.get("id") == target:
            return w
    for n in noticed:
        if n.get("key") == target:
            return n
    if better and better.get("key") == target:
        return better
    raise DomainError("not_found", "That line isn't on this debrief.")


def _settings(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
    row = conn.execute(
        "SELECT * FROM debrief_settings WHERE owner_id = ?", (ctx.owner_id,)
    ).fetchone()
    if row is None:
        return dict(DEFAULTS)
    return {
        "enabled": bool(row["enabled"]),
        "write_after": row["write_after"],
        "tone": row["tone"],
        "max_tasks": row["max_tasks"],
        "telegram": bool(row["telegram"]),
    }


def _save_settings(conn: sqlite3.Connection, ctx: OwnerContext, s: dict, clock: Clock) -> None:
    conn.execute(
        "INSERT INTO debrief_settings (owner_id, enabled, write_after, tone, max_tasks, telegram,"
        " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (owner_id) DO UPDATE SET"
        " enabled = excluded.enabled, write_after = excluded.write_after, tone = excluded.tone,"
        " max_tasks = excluded.max_tasks, telegram = excluded.telegram,"
        " updated_at = excluded.updated_at",
        (ctx.owner_id, int(s["enabled"]), s["write_after"], s["tone"], s["max_tasks"],
         int(s["telegram"]), stamp(clock.now())),
    )  # fmt: skip


def _today(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock) -> date:
    return clock.local_date(owner_timezone(conn, ctx))


def _parse(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise DomainError("invalid", "Give the date as YYYY-MM-DD.") from None


def _row(conn: sqlite3.Connection, ctx: OwnerContext, debrief_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM debriefs WHERE id = ? AND owner_id = ?", (debrief_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That debrief was not found.")
    return row


def _json(conn: sqlite3.Connection, ctx: OwnerContext, row: sqlite3.Row) -> dict:
    planned = json.loads(row["tasks_json"])
    for t in planned:
        if t.get("action_id"):
            action = conn.execute(
                "SELECT state FROM actions WHERE id = ? AND owner_id = ?",
                (t["action_id"], ctx.owner_id),
            ).fetchone()
            t["action_state"] = action["state"] if action else None
    return {
        "id": row["id"],
        "local_date": row["local_date"],
        "covers_date": row["covers_date"],
        "revision": row["revision"],
        "origin": row["origin"],
        "state": row["state"],
        "wording": row["wording"],
        "tone": row["tone"],
        "counts": json.loads(row["counts_json"]),
        "went_well": json.loads(row["went_well_json"]),
        "noticed": json.loads(row["noticed_json"]),
        "better": json.loads(row["better_json"]) if row["better_json"] else None,
        "tasks": planned,
        "note": row["note"],
        "reason": row["reason"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _summary(row: sqlite3.Row) -> dict:
    went_well = json.loads(row["went_well_json"])
    noticed = json.loads(row["noticed_json"])
    return {
        "id": row["id"],
        "local_date": row["local_date"],
        "covers_date": row["covers_date"],
        "origin": row["origin"],
        "state": row["state"],
        "went_well": len(went_well),
        "noticed": len(noticed),
        "first_line": (
            went_well[0]["text"] if went_well else (noticed[0]["text"] if noticed else "")
        ),
        "tasks": len(json.loads(row["tasks_json"])),
    }
