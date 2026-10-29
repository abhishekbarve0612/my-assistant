"""The weekly memory tidy-up, history chapters, and corrections that flow through (memory
research R10, R11, R12, R23).

Once a week (Sunday, his time) one `memory.week` job per owner:

- **Lapses** follow-ups nobody answered (continuity/followups.lapse).
- **Suggests clearing** stale memories (R12): inferred or legacy memories older than
  STALE_DAYS that no reply has used and he never came back to. Never a lasting or pinned one,
  and never his own stated facts. Each becomes a retire proposal he confirms or dismisses.
- **Merges and notices** (R10, with a live model): true duplicates become one update proposal
  plus retire proposals; up to three patterns of the week, each resting on two or more pieces
  of evidence, become memory proposals ("insights", D4). Nothing here changes a memory on its
  own; the owner confirms each. The insights switch turns the patterns off.
- **Writes history chapters** (R11): a week episode from that week's session episodes, per
  workspace, and on the first run of a month a month episode from the last month's weeks
  (episode_rollup, else made by rules from the titles).

When a memory is corrected or forgotten (R23), every episode that cited it, and every chapter
built from those, is removed in the same transaction, with its vector: a summary must never
keep a fact he took back. The next week's run writes the chapters again from what is left.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, timedelta

from assistant.agent import jobs as agent_jobs
from assistant.continuity import followups, memory, recall
from assistant.continuity.memory import LIVE, MemoryService, lasting, read_settings
from assistant.continuity.scope import owner_today
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService

MEMORY_WEEK = "memory.week"
STALE_DAYS = 60
STALE_LIMIT = 3
MEMORIES_SHOWN = 60
FALLBACK_CODES = {
    "budget_exceeded", "budget_not_configured", "budget_blocked", "unpriced", "output_rejected"
}  # fmt: skip


def week_of(day: date) -> tuple[date, date]:
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=6)


def queue_due(db: Database, clock: Clock, jobs: JobService) -> list[str]:
    """On Sunday (his time), queue this week's tidy-up for each owner, once."""
    with db.read() as conn:
        owners = [row["id"] for row in conn.execute("SELECT id FROM owners")]
    queued = []
    for owner_id in owners:
        ctx = OwnerContext(owner_id=owner_id, auth_session_id="worker:memory")
        with db.read() as conn:
            today = owner_today(conn, ctx, clock)
            if today.weekday() != 6 or not read_settings(conn, ctx)["memory_enabled"]:
                continue
        monday, _ = week_of(today)
        job = jobs.enqueue(
            ctx, None, MEMORY_WEEK, {"week_of": monday.isoformat()},
            f"memory_week:{owner_id}:{monday.isoformat()}",
        )  # fmt: skip
        queued.append(job.id)
    return queued


# R23: corrections flow through.


def _invalidate(conn: sqlite3.Connection, ctx: OwnerContext, record_id: str, change: str) -> None:
    if change not in ("edited", "forgotten"):
        return  # a retired fact was true when the summary was written
    doomed = [
        row["id"]
        for row in conn.execute(
            "SELECT id, sources_json FROM episodes WHERE owner_id = ?", (ctx.owner_id,)
        )
        if record_id in json.loads(row["sources_json"]).get("memories", [])
    ]
    while doomed:
        episode_id = doomed.pop()
        rolled = conn.execute(
            "SELECT rolled_into FROM episodes WHERE id = ?", (episode_id,)
        ).fetchone()
        conn.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
        conn.execute(
            "DELETE FROM chunk_embeddings WHERE kind = 'episode' AND item_key = ?", (episode_id,)
        )
        if rolled and rolled["rolled_into"]:
            doomed.append(rolled["rolled_into"])
        # The others in a deleted chapter can be rolled up again.
        conn.execute("UPDATE episodes SET rolled_into = NULL WHERE rolled_into = ?", (episode_id,))


memory.on_change(_invalidate)


# The weekly job


def stale(conn: sqlite3.Connection, ctx: OwnerContext, today: date) -> list[sqlite3.Row]:
    cutoff = (today - timedelta(days=STALE_DAYS)).isoformat()
    rows = conn.execute(
        f"SELECT * FROM memory_records WHERE owner_id = ? AND {LIVE}"
        " AND basis IN ('assistant_hypothesis', 'legacy_unknown') AND uses = 0 AND pinned = 0"
        " AND created_at < ? ORDER BY created_at LIMIT 20",
        (ctx.owner_id, cutoff),
    ).fetchall()
    return [r for r in rows if not lasting(r)][:STALE_LIMIT]


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db, clock, ctx = runtime.service.db, runtime.service.clock, job.ctx
    monday = date.fromisoformat(job.payload["week_of"])
    sunday = monday + timedelta(days=6)
    service = MemoryService(db, clock)
    with db.write() as conn:
        if not read_settings(conn, ctx)["memory_enabled"]:
            return {"skipped": "memory_off"}
        today = owner_today(conn, ctx, clock)
        lapsed = followups.lapse(conn, ctx, today, clock)
        insights_on = followups.switches(conn, ctx)["insights"]
        old = stale(conn, ctx, today)
    counts = {"lapsed": lapsed, "suggested_clearing": 0, "merges": 0, "insights": 0}
    for row in old:
        made = service.propose(
            ctx, row["kind"], row["text"], f"{job.id}:stale:{row['id']}",
            workspace_id=row["workspace_id"], personal=bool(row["personal"]), origin="session",
            op="retire", target_id=row["id"], source="tidy_stale",
        )  # fmt: skip
        counts["suggested_clearing"] += made["state"] == "proposed"
    for personal in (False, True):
        found = await _merge_and_notice(job, runtime, service, monday, sunday, personal,
                                        insights_on)  # fmt: skip
        counts["merges"] += found["merges"]
        counts["insights"] += found["insights"]
    counts["chapters"] = await _chapters(job, runtime, monday, sunday)
    with db.write() as conn:
        recall.refresh_sketch(conn, ctx, clock, today)
    return counts


async def _merge_and_notice(
    job, runtime, service: MemoryService, monday: date, sunday: date, personal: bool,
    insights_on: bool,
) -> dict:  # fmt: skip
    db, ctx = runtime.service.db, job.ctx
    with db.read() as conn:
        rows = conn.execute(
            f"SELECT * FROM memory_records WHERE owner_id = ? AND {LIVE} AND personal = ?"
            " ORDER BY created_at DESC LIMIT ?",
            (ctx.owner_id, int(personal), MEMORIES_SHOWN),
        ).fetchall()
        sessions = conn.execute(
            "SELECT id, title, summary FROM episodes WHERE owner_id = ? AND level = 'session'"
            " AND personal = ? AND ends_on BETWEEN ? AND ?",
            (ctx.owner_id, int(personal), monday.isoformat(), sunday.isoformat()),
        ).fetchall()
    if len(rows) < 2 and not sessions:
        return {"merges": 0, "insights": 0}
    material = {
        "today": sunday.isoformat(),
        "memories": [
            {"id": r["id"], "kind": r["kind"], "text": r["text"], "event_on": r["event_on"] or "",
             "uses": r["uses"], "returns": r["returns"]}
            for r in rows
        ],
        "sessions": [{"id": s["id"], "title": s["title"], "summary": s["summary"]}
                     for s in sessions],
    }  # fmt: skip
    try:
        result = await agent_jobs.call_policy(
            job, runtime, "memory_week_me" if personal else "memory_week",
            "This week's memory, as data:\n" + json.dumps(material, ensure_ascii=False),
        )  # fmt: skip
    except DomainError as exc:
        if exc.code not in FALLBACK_CODES:
            raise
        result = None
    if result is None:
        return {"merges": 0, "insights": 0}
    by_id = {r["id"]: r for r in rows}
    evidence_ids = set(by_id) | {s["id"] for s in sessions}
    out = {"merges": 0, "insights": 0}
    for i, merge in enumerate(result.data["merge"]):
        keep = by_id.get(merge["keep_id"])
        drops = [by_id[d] for d in merge["drop_ids"] if d in by_id and d != merge["keep_id"]]
        if keep is None or not drops or any(d["workspace_id"] != keep["workspace_id"]
                                            for d in drops):  # fmt: skip
            continue
        service.propose(
            ctx, keep["kind"], merge["text"], f"{job.id}:merge:{personal}:{i}",
            workspace_id=keep["workspace_id"], personal=personal, origin="session",
            op="update", target_id=keep["id"], source="tidy_merge",
        )  # fmt: skip
        for drop in drops:
            service.propose(
                ctx, drop["kind"], drop["text"], f"{job.id}:merge:{personal}:{i}:{drop['id']}",
                workspace_id=drop["workspace_id"], personal=personal, origin="session",
                op="retire", target_id=drop["id"], source="tidy_merge",
            )  # fmt: skip
        out["merges"] += 1
    for i, insight in enumerate(result.data["insights"] if insights_on else []):
        if len(set(insight["evidence"]) & evidence_ids) < 2:
            continue  # a pattern needs two real pieces of evidence
        made = service.propose(
            ctx, "note", insight["text"], f"{job.id}:insight:{personal}:{i}",
            workspace_id=None, personal=personal, origin="session", source="insight",
        )  # fmt: skip
        out["insights"] += made["state"] == "proposed"
    return out


async def _chapters(job, runtime, monday: date, sunday: date) -> int:
    """Week chapters for this week; on a month's first run, the last month's chapter."""
    made = 0
    db = runtime.service.db
    with db.read() as conn:
        groups = conn.execute(
            "SELECT DISTINCT workspace_id, personal FROM episodes WHERE owner_id = ?"
            " AND level = 'session' AND rolled_into IS NULL AND ends_on BETWEEN ? AND ?",
            (job.ctx.owner_id, monday.isoformat(), sunday.isoformat()),
        ).fetchall()
    for group in groups:
        made += await _rollup(job, runtime, "week", "session", monday, sunday, group)
    last_month_end = monday.replace(day=1) - timedelta(days=1)
    if monday.day <= 7:
        start = last_month_end.replace(day=1)
        with db.read() as conn:
            groups = conn.execute(
                "SELECT DISTINCT workspace_id, personal FROM episodes WHERE owner_id = ?"
                " AND level = 'week' AND rolled_into IS NULL AND ends_on BETWEEN ? AND ?",
                (job.ctx.owner_id, start.isoformat(), last_month_end.isoformat()),
            ).fetchall()
        for group in groups:
            made += await _rollup(job, runtime, "month", "week", start, last_month_end, group)
    return made


async def _rollup(job, runtime, level: str, below: str, start: date, end: date, group) -> int:
    db, clock, ctx = runtime.service.db, runtime.service.clock, job.ctx
    personal = bool(group["personal"])
    with db.read() as conn:
        parts = conn.execute(
            "SELECT * FROM episodes WHERE owner_id = ? AND level = ? AND rolled_into IS NULL"
            " AND workspace_id IS ? AND personal = ? AND ends_on BETWEEN ? AND ?"
            " ORDER BY starts_on",
            (ctx.owner_id, below, group["workspace_id"], int(personal), start.isoformat(),
             end.isoformat()),
        ).fetchall()  # fmt: skip
    if not parts:
        return 0
    material = [{"from": p["starts_on"], "to": p["ends_on"], "title": p["title"],
                 "summary": p["summary"]} for p in parts]  # fmt: skip
    data, origin = None, "rules"
    try:
        result = await agent_jobs.call_policy(
            job, runtime, "episode_rollup_me" if personal else "episode_rollup",
            f"The {level} from {start.isoformat()} to {end.isoformat()}, as data:\n"
            + json.dumps(material, ensure_ascii=False),
        )  # fmt: skip
    except DomainError as exc:
        if exc.code not in FALLBACK_CODES:
            raise
        result = None
    if result is not None:
        data, origin = result.data, "model"
    else:
        titles = [p["title"] for p in parts if p["title"]]
        data = {"title": (titles[0] if titles else level.title())[:80],
                "summary": ("Worked on: " + "; ".join(titles[:8]) + ".")[:600]}  # fmt: skip
    memories = sorted({m for p in parts for m in json.loads(p["sources_json"]).get("memories", [])})
    now = stamp(clock.now())
    episode_id = uuid.uuid4().hex
    with db.write() as conn:
        # Built from parts nobody rolled up meanwhile; a second run finds none left.
        ids = [p["id"] for p in parts]
        still = conn.execute(
            f"SELECT COUNT(*) FROM episodes WHERE id IN ({','.join('?' * len(ids))})"
            " AND rolled_into IS NULL",
            ids,
        ).fetchone()[0]
        if still != len(ids):
            return 0
        conn.execute(
            "INSERT INTO episodes (id, owner_id, workspace_id, personal, level, starts_on, ends_on,"
            " title, summary, origin, sources_json, revision, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (episode_id, ctx.owner_id, group["workspace_id"], int(personal), level,
             start.isoformat(), end.isoformat(), data["title"], data["summary"], origin,
             json.dumps({"episodes": ids, "memories": memories}), uuid.uuid4().hex, now, now),
        )  # fmt: skip
        conn.execute(
            f"UPDATE episodes SET rolled_into = ? WHERE id IN ({','.join('?' * len(ids))})",
            (episode_id, *ids),
        )
    return 1


register(MEMORY_WEEK, Handler(run=_run))
