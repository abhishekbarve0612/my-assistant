"""The context pack a reply is written from: built by fixed rules, no model call.

What goes in (the spec's "What letters can read"):

    this exchange      every message, in order
    earlier letters    the last 5 he let letters see, in full; older ones (90 days) as their
                       two-line notes; a letter marked private is left out entirely
    correspondents     the cast: who has written before, how, and how it landed
    about him          About me (goals, routine, work hours, motivators, topics to avoid)
    what he did        21 days of recorded activity, day by day: chat turns per workspace,
                       today's-session state, thread intentions met or not, bookmarks' next
                       steps, debrief findings, tasks and habits, and what happened to the
                       steps he accepted from earlier letters

Every record carries a short ref (`day:2026-11-09`, `action:3f2a91c0`) that the reading must
cite for any pattern it names, and the result is checked against the refs given. When the
records are thin the pack says so, so the letter doesn't guess.

Each ref also keeps where it points (the full letter, task or habit id, or the day), so a
reading's chips can link to the exact record (`reading.targets`).

Raw chat text never goes in, only counts and the outcomes the app recorded.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.core.contracts import OwnerContext

ACTIVITY_DAYS = 21
EARLIER_FULL = 5
EARLIER_DAYS = 90
LETTER_CHARS = 2_500
# About 10k tokens. Earlier letters are trimmed first, then the oldest activity.
PACK_CHARS = 40_000
THIN = 5


class Refs(dict):
    """Ref -> where it points ({"kind", "id"} or {"kind": "day", "date"}), or None."""

    def add(self, ref: str, target: dict | None = None) -> None:
        if target is not None or ref not in self:
            self[ref] = target


def build(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    now: datetime,
    timezone: str,
    letter_id: str,
    *,
    name: str = "",
    profile: dict | None = None,
) -> tuple[str, dict]:
    """The pack as text, and the inputs the reply's checks need (refs, correspondent ids)."""
    tz = ZoneInfo(timezone)
    local_now = now.astimezone(tz)
    refs = Refs()
    exchange = _exchange(conn, ctx, letter_id)
    cast = _cast(conn, ctx)
    earlier = _earlier(conn, ctx, letter_id, now, tz, refs)
    activity, count = _activity(conn, ctx, now, tz, refs)
    commitments = _commitments(conn, ctx, letter_id, tz, refs)
    about = _about(profile or {}, name)
    spaces = _spaces(conn, ctx)

    sections = [
        ("Now", _now_line(local_now)),
        ("About him (About me)", about or "Nothing filled in yet."),
        ("Correspondents who have written to him before", cast["text"] or "None yet."),
        ("Steps he accepted from earlier letters", commitments or "None yet."),
        (
            f"What he did, last {ACTIVITY_DAYS} days (recorded activity)",
            activity or "Nothing recorded.",
        ),
        ("Study spaces (for a study_session P.S.)", spaces["text"] or "None."),
        ("Earlier letters", earlier or "None. This is the first letter, or the rest are private."),
        ("This letter (the exchange so far, oldest first)", exchange),
    ]
    if count < THIN:
        sections.insert(
            1,
            (
                "Records note",
                f"The records are thin ({count} recorded activity entries in"
                f" {ACTIVITY_DAYS} days). Don't infer habits from absence; say what the records"
                " can't show.",
            ),
        )
    text = _fit(sections)
    for ref in refs:
        if ref.startswith("day:") and refs[ref] is None:
            refs[ref] = {"kind": "day", "date": ref[4:]}
    inputs = {
        "refs": sorted(refs),
        "targets": {ref: target for ref, target in sorted(refs.items()) if target},
        "correspondents": cast["ids"],
        "spaces": spaces["refs"],
        "space_ids": spaces["ids"],
        "thin": count < THIN,
    }
    return text, inputs


# Sections


def _now_line(local: datetime) -> str:
    hour = local.hour
    part = (
        "early morning" if hour < 6 else "morning" if hour < 12 else "afternoon"
        if hour < 17 else "evening" if hour < 21 else "late evening"
    )  # fmt: skip
    return f"{local:%A} {local.day} {local:%B %Y}, {local:%H:%M} ({part})."


def _about(profile: dict, name: str) -> str:
    lines = []
    if name:
        lines.append(f"Name: {name}.")
    for key, label in (
        ("goals", "Goals"),
        ("motivators", "What motivates him"),
        ("avoid_topics", "Topics to avoid"),
    ):
        values = [v for v in profile.get(key) or [] if v]
        if values:
            lines.append(f"{label}: " + "; ".join(str(v) for v in values) + ".")
    for key, label in (
        ("work_hours", "Work hours"),
        ("routine", "Routine"),
        ("weekly_availability", "Study time per week"),
    ):
        value = profile.get(key)
        if value:
            lines.append(f"{label}: {json.dumps(value, ensure_ascii=False)}")
    return "\n".join(lines)


def _exchange(conn: sqlite3.Connection, ctx: OwnerContext, letter_id: str) -> str:
    rows = conn.execute(
        "SELECT seq, author, body, signature, created_at FROM letter_messages"
        " WHERE letter_id = ? AND owner_id = ? ORDER BY seq",
        (letter_id, ctx.owner_id),
    ).fetchall()
    parts = []
    for row in rows:
        who = "He wrote" if row["author"] == "owner" else f"Reply from {row['signature'] or 'you'}"
        parts.append(f"[{row['seq']}] {who} ({row['created_at'][:16]}Z):\n{row['body']}")
    return "\n\n".join(parts)


def _cast(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
    rows = conn.execute(
        "SELECT * FROM correspondents WHERE owner_id = ? AND state = 'active'"
        " ORDER BY last_used_at DESC",
        (ctx.owner_id,),
    ).fetchall()
    lines, ids = [], []
    for row in rows:
        ids.append(row["id"])
        signals = json.loads(row["signals_json"] or "{}")
        landed = ", ".join(f"{k} {v}" for k, v in sorted(signals.items()) if v) or "no signals yet"
        lines.append(
            f"- id {row['id']}: “{row['signature']}”. Writes: {row['style']}"
            f" Notices: {(row['notices'] or '-').rstrip('.')}. Letters: {row['letters']}, last"
            f" {row['last_used_at'][:10]}. How it landed: {landed}."
        )
    return {"text": "\n".join(lines), "ids": ids}


def _spaces(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
    rows = conn.execute(
        "SELECT id, title FROM workspaces WHERE owner_id = ? AND archived_at IS NULL"
        " AND COALESCE(personal, 0) = 0 ORDER BY created_at",
        (ctx.owner_id,),
    ).fetchall()
    lines, refs, ids = [], [], {}
    for row in rows[:20]:
        ref = f"space:{row['id'][:8]}"
        refs.append(ref)
        ids[ref] = row["id"]
        lines.append(f"- {ref} “{_cut(row['title'], 80)}”")
    return {"text": "\n".join(lines), "refs": refs, "ids": ids}


def _earlier(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    letter_id: str,
    now: datetime,
    tz: ZoneInfo,
    refs: Refs,
) -> str:
    since = (now - timedelta(days=EARLIER_DAYS)).isoformat()
    letters = conn.execute(
        "SELECT l.id, l.subject, l.created_at, l.state, c.signature FROM letters l"
        " LEFT JOIN correspondents c ON c.id = l.correspondent_id"
        " WHERE l.owner_id = ? AND l.id != ? AND l.private = 0 AND l.created_at >= ?"
        " ORDER BY l.created_at DESC",
        (ctx.owner_id, letter_id, since),
    ).fetchall()
    parts = []
    for i, letter in enumerate(letters):
        ref = f"letter:{letter['id'][:8]}"
        refs.add(ref, {"kind": "letter", "id": letter["id"]})
        day = _local_day(letter["created_at"], tz)
        note = conn.execute(
            "SELECT note FROM letter_messages WHERE letter_id = ? AND author = 'assistant'"
            " AND note IS NOT NULL AND note != '' ORDER BY seq DESC LIMIT 1",
            (letter["id"],),
        ).fetchone()
        head = (
            f"- {ref} ({day}, “{letter['subject']}”, answered by"
            f" {letter['signature'] or 'nobody yet'}, {letter['state']})"
        )
        if i < EARLIER_FULL:
            first = conn.execute(
                "SELECT body FROM letter_messages WHERE letter_id = ? AND author = 'owner'"
                " ORDER BY seq LIMIT 1",
                (letter["id"],),
            ).fetchone()
            body = _cut(first["body"] if first else "", LETTER_CHARS)
            parts.append(f"{head}\n  He wrote: {body}\n  Note: {note['note'] if note else '-'}")
        else:
            parts.append(f"{head}\n  Note: {note['note'] if note else '-'}")
    return "\n".join(parts)


def _commitments(
    conn: sqlite3.Connection, ctx: OwnerContext, letter_id: str, tz: ZoneInfo, refs: Refs
) -> str:
    rows = conn.execute(
        "SELECT p.letter_id, p.title, p.result_json, p.decided_at FROM letter_proposals p"
        " JOIN letters l ON l.id = p.letter_id"
        " WHERE p.owner_id = ? AND p.state = 'used' AND p.kind IN ('next_step', 'small_plan')"
        " AND (l.private = 0 OR l.id = ?)"
        " ORDER BY p.decided_at DESC LIMIT 12",
        (ctx.owner_id, letter_id),
    ).fetchall()
    lines = []
    for row in rows:
        result = json.loads(row["result_json"] or "{}")
        for action_id in result.get("action_ids", []):
            action = conn.execute(
                "SELECT id, title, state, due_at, updated_at FROM actions"
                " WHERE id = ? AND owner_id = ?",
                (action_id, ctx.owner_id),
            ).fetchone()
            if action is None:
                continue
            ref = f"action:{action['id'][:8]}"
            refs.add(ref, {"kind": "action", "id": action["id"]})
            due = f", due {_local_day(action['due_at'], tz)}" if action["due_at"] else ""
            lines.append(
                f"- {ref} “{action['title']}” accepted {_local_day(row['decided_at'], tz)}"
                f"{due}: now {action['state']} (as of {_local_day(action['updated_at'], tz)})."
            )
    return "\n".join(lines)


def _activity(
    conn: sqlite3.Connection, ctx: OwnerContext, now: datetime, tz: ZoneInfo, refs: Refs
) -> tuple[str, int]:
    since_dt = now - timedelta(days=ACTIVITY_DAYS)
    since = since_dt.isoformat()
    days: dict[str, list[str]] = {}
    count = 0

    def add(day: str, line: str) -> None:
        nonlocal count
        days.setdefault(day, []).append(line)
        count += 1

    # One turn is one message from him and its reply.
    turns = conn.execute(
        "SELECT t.created_at, w.title, w.personal FROM turns t"
        " JOIN workspaces w ON w.id = t.workspace_id"
        " WHERE t.owner_id = ? AND t.created_at >= ?",
        (ctx.owner_id, since),
    ).fetchall()
    per_day: dict[tuple[str, str], int] = {}
    for row in turns:
        where = "Me (mentor chat)" if row["personal"] else row["title"]
        key = (_local_day(row["created_at"], tz), where)
        per_day[key] = per_day.get(key, 0) + 1
    for (day, where), n in sorted(per_day.items()):
        refs.add(f"day:{day}")
        add(day, f"{n} chat turn{'s' if n != 1 else ''} in {where}")

    for row in conn.execute(
        "SELECT day, minutes, state, step, note FROM daily_sessions"
        " WHERE owner_id = ? AND day >= ?",
        (ctx.owner_id, since_dt.astimezone(tz).date().isoformat()),
    ):
        refs.add(f"day:{row['day']}")
        note = f", his closing line: “{_cut(row['note'], 200)}”" if row["note"] else ""
        add(
            row["day"],
            f"today's session planned for {row['minutes']} min: {row['state']}"
            f" (reached {row['step']}){note}",
        )

    for row in conn.execute(
        "SELECT thread_id, text, status, created_at FROM thread_intentions"
        " WHERE owner_id = ? AND created_at >= ?",
        (ctx.owner_id, since),
    ):
        ref = f"intention:{row['thread_id'][:8]}"
        refs.add(ref, {"kind": "thread", "id": row["thread_id"]})
        add(
            _local_day(row["created_at"], tz),
            f"{ref} said the session was for “{_cut(row['text'], 160)}”: {row['status']}",
        )

    for row in conn.execute(
        "SELECT seq, next_step, created_at FROM bookmarks"
        " WHERE owner_id = ? AND created_at >= ? AND next_step IS NOT NULL AND next_step != ''"
        " ORDER BY seq DESC LIMIT 6",
        (ctx.owner_id, since),
    ):
        ref = f"bookmark:{row['seq']}"
        refs.add(ref)
        add(
            _local_day(row["created_at"], tz),
            f"{ref} next step left after a session: “{_cut(row['next_step'], 200)}”",
        )

    for row in conn.execute(
        "SELECT local_date, noticed_json, state FROM debriefs"
        " WHERE owner_id = ? AND local_date >= ? AND state = 'ready'"
        " ORDER BY local_date DESC LIMIT 3",
        (ctx.owner_id, since_dt.astimezone(tz).date().isoformat()),
    ):
        noticed = [n.get("text", "") for n in json.loads(row["noticed_json"] or "[]")]
        if noticed:
            ref = f"debrief:{row['local_date']}"
            refs.add(ref, {"kind": "debrief", "date": row["local_date"]})
            add(row["local_date"], f"{ref} learning debrief noticed: " + " | ".join(noticed[:3]))

    for row in conn.execute(
        "SELECT id, title, state, due_at, created_at, updated_at FROM actions"
        " WHERE owner_id = ? AND (updated_at >= ? OR state IN ('accepted', 'in_progress'))"
        " AND state != 'suggested' ORDER BY updated_at DESC LIMIT 15",
        (ctx.owner_id, since),
    ):
        ref = f"action:{row['id'][:8]}"
        refs.add(ref, {"kind": "action", "id": row["id"]})
        due = f", due {_local_day(row['due_at'], tz)}" if row["due_at"] else ""
        add(
            _local_day(row["updated_at"], tz),
            f"{ref} task “{_cut(row['title'], 120)}”: {row['state']}{due}"
            f" (added {_local_day(row['created_at'], tz)})",
        )

    for row in conn.execute(
        "SELECT e.id, e.title, c.outcome, c.local_date, c.note FROM habit_checkins c"
        " JOIN habit_experiments e ON e.id = c.experiment_id"
        " WHERE c.owner_id = ? AND c.created_at >= ?",
        (ctx.owner_id, since),
    ):
        ref = f"habit:{row['id'][:8]}"
        refs.add(ref, {"kind": "habit", "id": row["id"]})
        note = f" (“{_cut(row['note'], 120)}”)" if row["note"] else ""
        add(row["local_date"], f"{ref} habit “{row['title']}”: {row['outcome']}{note}")
    for row in conn.execute(
        "SELECT id, title, state, active_since FROM habit_experiments"
        " WHERE owner_id = ? AND state = 'active'",
        (ctx.owner_id,),
    ):
        ref = f"habit:{row['id'][:8]}"
        refs.add(ref, {"kind": "habit", "id": row["id"]})
        since_day = (row["active_since"] or "")[:10] or _local_day(now.isoformat(), tz)
        add(since_day, f"{ref} habit experiment “{row['title']}” active")

    lines = []
    for day in sorted(days, reverse=True):
        refs.add(f"day:{day}")
        lines.append(f"day:{day} ({date.fromisoformat(day):%a}): " + "; ".join(days[day]) + ".")
    return "\n".join(lines), count


# Helpers


def _fit(sections: list[tuple[str, str]]) -> str:
    """Join the sections, cutting earlier letters and then old activity to stay in budget."""

    def joined() -> str:
        return "\n\n".join(f"## {title}\n{body}" for title, body in sections)

    text = joined()
    for title in ("Earlier letters", f"What he did, last {ACTIVITY_DAYS} days (recorded activity)"):
        if len(text) <= PACK_CHARS:
            break
        index = next(i for i, (t, _) in enumerate(sections) if t == title)
        lines = sections[index][1].split("\n")
        while lines and len(text) > PACK_CHARS:
            lines.pop()
            sections[index] = (title, "\n".join(lines) + "\n(older entries left out for space)")
            text = joined()
    return text


def _local_day(stamp: str | None, tz: ZoneInfo) -> str:
    if not stamp:
        return ""
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return stamp[:10]
    if moment.tzinfo is None:
        return moment.date().isoformat()
    return moment.astimezone(tz).date().isoformat()


def _cut(text: str, limit: int) -> str:
    text = " ".join((text or "").split()) if limit < 1_000 else (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
