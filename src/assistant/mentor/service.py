"""The Me mentor's records and rules: routine nudges, suggestions, and reflections.

Everything here is deterministic; a paid model only words suggestions (mentor/wording.py)
and leads onboarding (mentor/onboarding.py). The rules:

- Every nudge type starts off. Eye breaks and stretches fall inside the day's work hours
  (skipping a lunch span); lunch and wind-down sit on About me routine anchors. A day with
  no work hours has no work-hour nudges, and nothing falls in quiet hours.
- Suggestions come only from practices the owner chose for a personal goal, each with a
  smaller version. Generating a day's suggestions again returns the same ones.
- After the owner reports tiredness the next suggestion is the smaller version; after pain
  or illness it is rest; after a request to stop there is none until they resume. A missed
  day brings the smaller version, never a bigger one, a debt, or a streak penalty.
- A suggestion becomes an action only when the owner accepts it.
- Reflections are personal records. Crisis language gets the care response.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.continuity.profile import ProfileService
from assistant.continuity.scope import clean_text, not_found
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.mentor import ports
from assistant.mentor.models import (
    BUILT_IN_KINDS,
    ROUTINE_KINDS,
    Reflection,
    RoutineItem,
    Suggestion,
)

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
QUIET_HOURS = (time(22, 0), time(8, 0))
DEFAULT_SCHEDULES = {
    "eye_break": {"every_minutes": 60},
    "stretch": {"every_minutes": 90},
    "lunch": {"anchor": "lunch"},
    "wind_down": {"anchor": "sleep", "minutes_before": 60},
}
TITLES = {
    "eye_break": "Eye break",
    "stretch": "Stand and stretch",
    "lunch": "Lunch",
    "wind_down": "Wind down",
}
MAX_SUGGESTIONS = 3
SIGNAL_KINDS = {"tired", "pain", "illness", "stop"}
REST_TEXT = "Rest today. Looking after yourself counts."
REST_SMALLER = "Nothing at all is fine too."

# Crisis language, English and Hinglish (after Chatty's patterns). Resources checked
# 2026-10-17 for India; re-check before relying on them elsewhere.
_CRISIS = re.compile(
    r"\b(suicid\w*|kill myself|end it all|end my life|self[- ]harm|hurt myself|want to die|"
    r"don'?t want to (live|be here)|no reason to live|"
    r"marna chaht(a|i|e)|mar jaana chaht\w*|mar jaau+n|jeena nahi|jeene ka (mann|man) nahi|"
    r"zindagi khatam|sab khatam kar\w*|khud ko (khatam|nuksaan|hurt)\w*)",
    re.IGNORECASE,
)
# Harm to others reads differently in a technical sentence: "kill them all" about worker
# threads is not a crisis. The exclusion applies to this branch only, never to self-harm.
_HARM_OTHERS = re.compile(
    r"\b(kill|hurt|harm) (someone|somebody|him|her|them|people|everyone)\b", re.IGNORECASE
)
_TECHNICAL = re.compile(
    r"\b(process(es)?|threads?|pids?|jobs?|tasks?|workers?|containers?|pods?|daemons?|"
    r"servers?|sessions?|connections?|queries|query|zombies?|signals?|sig(term|kill|int)|"
    r"docker|kubectl|kubernetes|linux|bash|shell|script|terminal|ports?|services?|"
    r"goroutines?|coroutines?|executor|shutdown|kill -9)\b",
    re.IGNORECASE,
)
CARE_RESPONSE = (
    "I'm really glad you told me, and I'm taking it seriously. You don't have to carry this "
    "alone. Are you safe right now? Please reach out to someone you trust today, or talk to "
    "a trained person at Tele-MANAS on 14416 (free, any time). If you or someone else is in "
    "immediate danger, call 112. I'm not a counsellor or a doctor, but I'm here to keep "
    "talking."
)


def is_crisis(message: str) -> bool:
    if _CRISIS.search(message):
        return True
    return bool(_HARM_OTHERS.search(message)) and not _TECHNICAL.search(message)


def _routine(row: sqlite3.Row) -> RoutineItem:
    return RoutineItem(
        id=row["id"],
        kind=row["kind"],
        schedule=json.loads(row["schedule_json"]),
        enabled=bool(row["enabled"]),
        title=row["title"],
        revision=row["revision"],
    )


def _suggestion(row: sqlite3.Row) -> Suggestion:
    return Suggestion(
        id=row["id"],
        goal_id=row["goal_id"],
        text=row["text"],
        minutes=row["minutes"],
        smaller_version=row["smaller_version"],
        kind=row["kind"],
        state=row["state"],
        local_date=row["local_date"],
        practice_id=row["practice_id"],
        action_id=row["action_id"],
    )


def _practice(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "goal_id": row["goal_id"],
        "title": row["title"],
        "minutes": row["minutes"],
        "smaller_version": row["smaller_version"],
        "smaller_minutes": row["smaller_minutes"],
        "state": row["state"],
        "created_at": row["created_at"],
    }


def _parse_clock(value: str) -> time | None:
    try:
        hours, minutes = value.split(":")
        return time(int(hours), int(minutes))
    except ValueError:
        return None


def anchor_span(value: str | None) -> tuple[time, time | None] | None:
    """ "13:00" or "13:00-13:45" from an About me routine anchor; None for plain text."""
    if not value:
        return None
    start, _, end = value.partition("-")
    begin = _parse_clock(start.strip())
    if begin is None:
        return None
    finish = _parse_clock(end.strip()) if end else None
    return begin, finish


def _in_quiet_hours(at: time, quiet: tuple[time, time]) -> bool:
    start, end = quiet
    if start <= end:
        return start <= at < end
    return at >= start or at < end


def _validate_schedule(kind: str, schedule: dict) -> dict:
    if not isinstance(schedule, dict):
        raise DomainError("invalid", "A schedule must be an object.")
    merged = {**DEFAULT_SCHEDULES.get(kind, {}), **schedule}
    if kind in {"eye_break", "stretch"}:
        every = merged.get("every_minutes")
        if not isinstance(every, int) or not 20 <= every <= 240:
            raise DomainError("invalid", "Repeat every 20 to 240 minutes.")
        return {"every_minutes": every}
    if kind == "lunch":
        return {"anchor": "lunch"}
    if kind == "wind_down":
        before = merged.get("minutes_before", 60)
        if not isinstance(before, int) or not 0 <= before <= 180:
            raise DomainError("invalid", "Wind down 0 to 180 minutes before sleep.")
        return {"anchor": "sleep", "minutes_before": before}
    title = clean_text(merged.get("title", ""), "A title", 80)
    days = merged.get("days", list(WEEKDAYS))
    if not isinstance(days, list) or not set(days) <= set(WEEKDAYS):
        raise DomainError("invalid", "Days must be mon to sun.")
    out = {"title": title, "days": [d for d in WEEKDAYS if d in days]}
    if "at" in merged:
        if _parse_clock(str(merged["at"])) is None:
            raise DomainError("invalid", "A custom nudge time is HH:MM.")
        out["at"] = merged["at"]
    elif merged.get("anchor") in {"wake", "morning", "lunch", "evening", "night", "sleep"}:
        out["anchor"] = merged["anchor"]
    else:
        raise DomainError("invalid", "A custom nudge needs a time or a routine anchor.")
    return out


class MentorService:
    def __init__(self, db: Database, clock: Clock, profiles: ProfileService | None = None) -> None:
        self.db = db
        self.clock = clock
        self.profiles = profiles or ProfileService(db, clock)

    # Routine

    def routine(self, ctx: OwnerContext) -> list[RoutineItem]:
        """Every routine item, including the built-in types (off until the owner opts in)."""
        with self.db.write() as conn:
            self._ensure_built_ins(conn, ctx)
            rows = conn.execute(
                "SELECT * FROM routine_items WHERE owner_id = ? ORDER BY created_at, rowid",
                (ctx.owner_id,),
            ).fetchall()
        return [_routine(row) for row in rows]

    def configure(
        self, ctx: OwnerContext, kind: str, enabled: bool, schedule: dict, request_id: str
    ) -> RoutineItem:
        """Turn a built-in type on or off and set its schedule, or add a custom item."""
        if kind not in ROUTINE_KINDS:
            raise DomainError("invalid", f"Unknown routine type: {kind}.")
        cleaned = _validate_schedule(kind, schedule)
        payload = {"kind": kind, "enabled": bool(enabled), "schedule": cleaned}

        def mutation(conn: sqlite3.Connection) -> dict:
            now = stamp(self.clock.now())
            if kind == "custom":
                item_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO routine_items (id, owner_id, kind, title, schedule_json,"
                    " enabled, revision, created_at, updated_at)"
                    " VALUES (?, ?, 'custom', ?, ?, ?, ?, ?, ?)",
                    (
                        item_id,
                        ctx.owner_id,
                        cleaned["title"],
                        json.dumps(cleaned),
                        int(bool(enabled)),
                        uuid.uuid4().hex,
                        now,
                        now,
                    ),
                )
            else:
                self._ensure_built_ins(conn, ctx)
                conn.execute(
                    "UPDATE routine_items SET schedule_json = ?, enabled = ?, revision = ?,"
                    " updated_at = ? WHERE owner_id = ? AND kind = ?",
                    (
                        json.dumps(cleaned),
                        int(bool(enabled)),
                        uuid.uuid4().hex,
                        now,
                        ctx.owner_id,
                        kind,
                    ),
                )
                item_id = conn.execute(
                    "SELECT id FROM routine_items WHERE owner_id = ? AND kind = ?",
                    (ctx.owner_id, kind),
                ).fetchone()["id"]
            return _routine(self._routine_row(conn, ctx, item_id)).to_json()

        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, "routine.configure", payload, mutation, self.clock
            )
        return RoutineItem(**done)

    def set_enabled(
        self, ctx: OwnerContext, item_id: str, enabled: bool, request_id: str
    ) -> RoutineItem:
        def mutation(conn: sqlite3.Connection) -> dict:
            self._routine_row(conn, ctx, item_id)
            conn.execute(
                "UPDATE routine_items SET enabled = ?, revision = ?, updated_at = ? WHERE id = ?",
                (int(bool(enabled)), uuid.uuid4().hex, stamp(self.clock.now()), item_id),
            )
            return _routine(self._routine_row(conn, ctx, item_id)).to_json()

        payload = {"id": item_id, "enabled": bool(enabled)}
        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, "routine.enable", payload, mutation, self.clock
            )
        return RoutineItem(**done)

    def nudges(
        self,
        ctx: OwnerContext,
        local_date: str,
        quiet_hours: tuple[time, time] = QUIET_HOURS,
    ) -> list[dict]:
        """The day's routine nudges, in time order. No model call; reminders deliver them."""
        day = date.fromisoformat(local_date)
        weekday = WEEKDAYS[day.weekday()]
        profile = self.profiles.get(ctx)
        with self.db.read() as conn:
            tz = conn.execute(
                "SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)
            ).fetchone()["timezone"]
            items = [
                _routine(row)
                for row in conn.execute(
                    "SELECT * FROM routine_items WHERE owner_id = ? AND enabled = 1"
                    " ORDER BY created_at, rowid",
                    (ctx.owner_id,),
                )
            ]
        work = profile.work_hours.get(weekday)
        lunch = anchor_span(profile.routine.get("lunch"))
        out = []
        for item in items:
            for at in self._times(item, weekday, work, lunch, profile.routine):
                if _in_quiet_hours(at, quiet_hours):
                    continue
                moment = datetime.combine(day, at, ZoneInfo(tz))
                out.append(
                    {
                        "routine_item_id": item.id,
                        "kind": item.kind,
                        "title": item.title,
                        "local_time": at.strftime("%H:%M"),
                        "at": moment.astimezone(ZoneInfo("UTC")).isoformat(),
                    }
                )
        return sorted(out, key=lambda n: (n["at"], n["kind"]))

    @staticmethod
    def _times(
        item: RoutineItem,
        weekday: str,
        work: dict | None,
        lunch: tuple[time, time | None] | None,
        anchors: dict,
    ) -> list[time]:
        schedule = item.schedule
        if item.kind in {"eye_break", "stretch"}:
            if not work:
                return []
            start = datetime.combine(date.min, _parse_clock(work["start"]))
            end = datetime.combine(date.min, _parse_clock(work["end"]))
            step = timedelta(minutes=schedule["every_minutes"])
            times, at = [], start + step
            while at < end:
                moment = at.time()
                in_lunch = lunch and lunch[1] and lunch[0] <= moment < lunch[1]
                if not in_lunch:
                    times.append(moment)
                at += step
            return times
        if item.kind == "custom" and weekday not in schedule.get("days", WEEKDAYS):
            return []
        if "at" in schedule:
            return [_parse_clock(schedule["at"])]
        span = anchor_span(anchors.get(schedule.get("anchor")))
        if span is None:
            return []  # the anchor is unset or plain text, so it has no time
        if item.kind == "wind_down":
            moment = datetime.combine(date.min + timedelta(days=1), span[0])
            return [(moment - timedelta(minutes=schedule["minutes_before"])).time()]
        return [span[0]]

    def _ensure_built_ins(self, conn: sqlite3.Connection, ctx: OwnerContext) -> None:
        now = stamp(self.clock.now())
        for kind in BUILT_IN_KINDS:
            conn.execute(
                "INSERT OR IGNORE INTO routine_items (id, owner_id, kind, title, schedule_json,"
                " enabled, revision, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    ctx.owner_id,
                    kind,
                    TITLES[kind],
                    json.dumps(DEFAULT_SCHEDULES[kind]),
                    uuid.uuid4().hex,
                    now,
                    now,
                ),
            )

    @staticmethod
    def _routine_row(conn: sqlite3.Connection, ctx: OwnerContext, item_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM routine_items WHERE id = ? AND owner_id = ?", (item_id, ctx.owner_id)
        ).fetchone()
        if row is None:
            raise not_found("routine item")
        return row

    # Practices and suggestions

    def add_practice(
        self,
        ctx: OwnerContext,
        goal_id: str,
        title: str,
        minutes: int,
        smaller_version: str,
        smaller_minutes: int,
        request_id: str,
    ) -> dict:
        """A small step the owner chose for one of their personal goals."""
        goal_id = clean_text(goal_id, "The goal", 200)
        title = clean_text(title, "The practice", 200)
        smaller = clean_text(smaller_version, "The smaller version", 200)
        if not isinstance(minutes, int) or not 1 <= minutes <= 120:
            raise DomainError("invalid", "A practice takes 1 to 120 minutes.")
        if not isinstance(smaller_minutes, int) or not 0 <= smaller_minutes <= minutes:
            raise DomainError("invalid", "The smaller version must take no longer.")
        payload = {
            "goal_id": goal_id,
            "title": title,
            "minutes": minutes,
            "smaller_version": smaller,
            "smaller_minutes": smaller_minutes,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            states = ports.goal_states(conn, ctx)
            if states is not None and goal_id not in states:
                raise not_found("personal goal")
            practice_id = uuid.uuid4().hex
            now = stamp(self.clock.now())
            conn.execute(
                "INSERT INTO personal_practices (id, owner_id, goal_id, title, minutes,"
                " smaller_version, smaller_minutes, state, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    practice_id,
                    ctx.owner_id,
                    goal_id,
                    title,
                    minutes,
                    smaller,
                    smaller_minutes,
                    now,
                    now,
                ),
            )
            return _practice(self._practice_row(conn, ctx, practice_id))

        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "practice.add", payload, mutation, self.clock)

    def practices(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM personal_practices WHERE owner_id = ? ORDER BY created_at, rowid",
                (ctx.owner_id,),
            ).fetchall()
        return [_practice(row) for row in rows]

    def pause_practice(self, ctx: OwnerContext, practice_id: str, request_id: str) -> dict:
        return self._set_practice(ctx, practice_id, "paused", request_id)

    def resume_practice(self, ctx: OwnerContext, practice_id: str, request_id: str) -> dict:
        return self._set_practice(ctx, practice_id, "active", request_id)

    def _set_practice(
        self, ctx: OwnerContext, practice_id: str, state: str, request_id: str
    ) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            self._practice_row(conn, ctx, practice_id)
            conn.execute(
                "UPDATE personal_practices SET state = ?, updated_at = ? WHERE id = ?",
                (state, stamp(self.clock.now()), practice_id),
            )
            return _practice(self._practice_row(conn, ctx, practice_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                f"practice.{state}",
                {"id": practice_id},
                mutation,
                self.clock,
            )

    def report(
        self,
        ctx: OwnerContext,
        kind: str,
        goal_id: str | None,
        note: str | None,
        request_id: str,
    ) -> dict:
        """The owner says they are tired, unwell, in pain, or want the mentor to stop."""
        if kind not in SIGNAL_KINDS:
            raise DomainError("invalid", f"Unknown signal: {kind}.")
        note = clean_text(note, "A note", 500, required=False) if note else None
        payload = {"kind": kind, "goal_id": goal_id, "note": note}

        def mutation(conn: sqlite3.Connection) -> dict:
            now = self.clock.now()
            today = self._today(conn, ctx)
            signal_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO wellbeing_signals (id, owner_id, kind, goal_id, note, local_date,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (signal_id, ctx.owner_id, kind, goal_id, note, today.isoformat(), stamp(now)),
            )
            if kind == "stop":
                conn.execute(
                    "UPDATE personal_practices SET state = 'paused', updated_at = ?"
                    " WHERE owner_id = ? AND (? IS NULL OR goal_id = ?)",
                    (stamp(now), ctx.owner_id, goal_id, goal_id),
                )
            return {
                "id": signal_id,
                "kind": kind,
                "goal_id": goal_id,
                "local_date": today.isoformat(),
            }

        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "mentor.signal", payload, mutation, self.clock)

    def suggest(self, ctx: OwnerContext, local_date: str) -> list[Suggestion]:
        """The day's suggestions. Asking again returns the same ones unless the owner has
        reported something since, which replaces any not yet acted on."""
        day = date.fromisoformat(local_date)
        with self.db.write() as conn:
            current = conn.execute(
                "SELECT * FROM mentor_suggestions WHERE owner_id = ? AND local_date = ?"
                " AND state != 'withdrawn' ORDER BY created_at, rowid",
                (ctx.owner_id, local_date),
            ).fetchall()
            signals = conn.execute(
                "SELECT rowid AS mark, kind, goal_id FROM wellbeing_signals WHERE owner_id = ?"
                " AND local_date BETWEEN ? AND ? ORDER BY rowid",
                (ctx.owner_id, (day - timedelta(days=1)).isoformat(), local_date),
            ).fetchall()
            latest_mark = max((s["mark"] for s in signals), default=0)
            generated_mark = conn.execute(
                "SELECT MAX(signal_mark) FROM mentor_suggestions WHERE owner_id = ?"
                " AND local_date = ?",
                (ctx.owner_id, local_date),
            ).fetchone()[0]
            states = ports.goal_states(conn, ctx)
            settled_practices = {
                row["practice_id"]
                for row in current
                if row["state"] in {"accepted", "done", "skipped"}
            }
            active = [
                row
                for row in conn.execute(
                    "SELECT id, goal_id FROM personal_practices WHERE owner_id = ?"
                    " AND state = 'active' ORDER BY created_at, rowid",
                    (ctx.owner_id,),
                )
                if (states is None or states.get(row["goal_id"]) == "active")
                and row["id"] not in settled_practices
            ]
            unwell = {s["goal_id"] for s in signals if s["kind"] in {"pain", "illness"}}
            rest = active and (None in unwell or unwell & {p["goal_id"] for p in active})
            expected = (
                ({None} if None not in settled_practices else set())
                if rest
                else {p["id"] for p in active[:MAX_SUGGESTIONS]}
            )
            pending = {row["practice_id"] for row in current if row["state"] == "suggested"}
            if generated_mark is not None and generated_mark >= latest_mark and pending == expected:
                return [_suggestion(row) for row in current]
            conn.execute(
                "UPDATE mentor_suggestions SET state = 'withdrawn' WHERE owner_id = ?"
                " AND local_date = ? AND state = 'suggested'",
                (ctx.owner_id, local_date),
            )
            settled = {
                row["practice_id"]
                for row in current
                if row["state"] in {"accepted", "done", "skipped"}
            }
            self._generate(conn, ctx, local_date, signals, settled, latest_mark)
            rows = conn.execute(
                "SELECT * FROM mentor_suggestions WHERE owner_id = ? AND local_date = ?"
                " AND state != 'withdrawn' ORDER BY created_at, rowid",
                (ctx.owner_id, local_date),
            ).fetchall()
        return [_suggestion(row) for row in rows]

    def _generate(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        local_date: str,
        signals: list[sqlite3.Row],
        settled: set,
        mark: int,
    ) -> None:
        # `mark` is the newest signal this generation accounts for; a newer one regenerates.
        stamped = (stamp(self.clock.now()), mark)
        unwell = {s["goal_id"] for s in signals if s["kind"] in {"pain", "illness"}}
        tired = {s["goal_id"] for s in signals if s["kind"] == "tired"}
        states = ports.goal_states(conn, ctx)
        practices = [
            row
            for row in conn.execute(
                "SELECT * FROM personal_practices WHERE owner_id = ? AND state = 'active'"
                " ORDER BY created_at, rowid",
                (ctx.owner_id,),
            )
            if states is None or states.get(row["goal_id"]) == "active"
        ]
        practices = [p for p in practices if p["id"] not in settled]
        if not practices:
            return
        if None in unwell or unwell & {p["goal_id"] for p in practices}:
            # Pain or illness: one rest suggestion and no practice at all.
            self._insert(
                conn,
                ctx,
                local_date,
                None,
                practices[0]["goal_id"],
                "rest",
                REST_TEXT,
                0,
                REST_SMALLER,
                stamped,
            )
            return
        for practice in practices[:MAX_SUGGESTIONS]:
            smaller = (
                None in tired
                or practice["goal_id"] in tired
                or self._missed_last_time(conn, ctx, practice["id"], local_date)
            )
            if smaller:
                text, minutes = practice["smaller_version"], practice["smaller_minutes"]
                fallback = "Or skip it today; that's fine."
            else:
                text, minutes = practice["title"], practice["minutes"]
                fallback = practice["smaller_version"]
            self._insert(
                conn,
                ctx,
                local_date,
                practice["id"],
                practice["goal_id"],
                "practice",
                text,
                minutes,
                fallback,
                stamped,
            )

    @staticmethod
    def _missed_last_time(
        conn: sqlite3.Connection, ctx: OwnerContext, practice_id: str, local_date: str
    ) -> bool:
        row = conn.execute(
            "SELECT state FROM mentor_suggestions WHERE owner_id = ? AND practice_id = ?"
            " AND local_date < ? AND state != 'withdrawn' ORDER BY local_date DESC, rowid DESC"
            " LIMIT 1",
            (ctx.owner_id, practice_id, local_date),
        ).fetchone()
        return row is not None and row["state"] in {"suggested", "skipped"}

    @staticmethod
    def _insert(
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        local_date: str,
        practice_id: str | None,
        goal_id: str,
        kind: str,
        text: str,
        minutes: int,
        smaller_version: str,
        stamped: tuple[str, int],
    ) -> None:
        conn.execute(
            "INSERT INTO mentor_suggestions (id, owner_id, practice_id, goal_id, local_date,"
            " kind, text, minutes, smaller_version, state, signal_mark, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'suggested', ?, ?)",
            (
                uuid.uuid4().hex,
                ctx.owner_id,
                practice_id,
                goal_id,
                local_date,
                kind,
                text,
                minutes,
                smaller_version,
                stamped[1],
                stamped[0],
            ),
        )

    def decide(self, ctx: OwnerContext, suggestion_id: str, decision: str, request_id: str) -> dict:
        """Accept (it becomes an action), skip, or mark done. Nothing else changes it."""
        target = {"accept": "accepted", "skip": "skipped", "done": "done"}.get(decision)
        if target is None:
            raise DomainError("invalid", "Accept, skip, or mark a suggestion done.")
        with self.db.read() as conn:
            row = self._suggestion_row(conn, ctx, suggestion_id)
        action_id = None
        if target == "accepted" and row["state"] == "suggested":
            # Outside our transaction; the coaching side is idempotent by request ID.
            action_id = ports.accept_suggestion(
                self.db, self.clock, ctx, _suggestion(row).to_json(), f"{request_id}:action"
            )

        def mutation(conn: sqlite3.Connection) -> dict:
            current = self._suggestion_row(conn, ctx, suggestion_id)
            allowed = {"suggested", target}
            if target in {"done", "skipped"}:
                allowed.add("accepted")
            if current["state"] not in allowed:
                raise DomainError("conflict", f"This suggestion was already {current['state']}.")
            if current["action_id"] and target in {"done", "skipped"}:
                from assistant.coaching.service import CoachingService, load_action

                action = load_action(conn, ctx, current["action_id"])
                desired = "completed" if target == "done" else "dropped"
                if action["state"] not in {"completed", "dropped"}:
                    CoachingService(self.db, self.clock)._update(
                        conn,
                        ctx,
                        action,
                        desired,
                        {
                            key: action[key]
                            for key in ("title", "minutes", "finish_condition", "deferred_until")
                        },
                    )
            conn.execute(
                "UPDATE mentor_suggestions SET state = ?, decided_at = ?,"
                " action_id = COALESCE(?, action_id) WHERE id = ?",
                (target, stamp(self.clock.now()), action_id, suggestion_id),
            )
            return _suggestion(self._suggestion_row(conn, ctx, suggestion_id)).to_json()

        payload = {"id": suggestion_id, "decision": decision}
        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "suggestion.decide", payload, mutation, self.clock
            )

    # Reflections

    def reflect(
        self, ctx: OwnerContext, message: str, request_id: str, next_step: str | None = None
    ) -> Reflection:
        """Keep a reflection as a personal record. Crisis language gets the care response."""
        message = clean_text(message, "A reflection", 4_000)
        if next_step is not None:
            next_step = clean_text(next_step, "The next step", 300, required=False) or None
        crisis = is_crisis(message)
        payload = {"message": message, "next_step": next_step}

        def mutation(conn: sqlite3.Connection) -> dict:
            reflection_id = uuid.uuid4().hex
            now = stamp(self.clock.now())
            conn.execute(
                "INSERT INTO reflections (id, owner_id, summary, next_step, crisis, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (reflection_id, ctx.owner_id, message, next_step, int(crisis), now),
            )
            return {"id": reflection_id}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "reflection.create", payload, mutation, self.clock
            )
            row = conn.execute("SELECT * FROM reflections WHERE id = ?", (made["id"],)).fetchone()
        return self._reflection(row)

    def reflections(self, ctx: OwnerContext, limit: int = 50) -> list[Reflection]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM reflections WHERE owner_id = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (ctx.owner_id, max(1, min(limit, 200))),
            ).fetchall()
        return [self._reflection(row) for row in rows]

    @staticmethod
    def _reflection(row: sqlite3.Row) -> Reflection:
        return Reflection(
            id=row["id"],
            summary=row["summary"],
            next_step=row["next_step"],
            personal=True,
            care_response=CARE_RESPONSE if row["crisis"] else None,
            created_at=row["created_at"],
        )

    def _today(self, conn: sqlite3.Connection, ctx: OwnerContext) -> date:
        tz = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
        return self.clock.local_date(tz["timezone"])

    @staticmethod
    def _practice_row(conn: sqlite3.Connection, ctx: OwnerContext, practice_id: str):
        row = conn.execute(
            "SELECT * FROM personal_practices WHERE id = ? AND owner_id = ?",
            (practice_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("practice")
        return row

    @staticmethod
    def _suggestion_row(conn: sqlite3.Connection, ctx: OwnerContext, suggestion_id: str):
        row = conn.execute(
            "SELECT * FROM mentor_suggestions WHERE id = ? AND owner_id = ?",
            (suggestion_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("suggestion")
        return row
