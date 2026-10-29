"""Building a learning map from his own sources (whole-app plan R3), the way roadmap.sh turns a
topic into a roadmap, but from the material he already has.

The `map.build` job reads the outline of his sources (each section's heading and opening
lines), and asks the map_outline policy for the subject's topics in teaching order: each with
a reason it matters, what it needs first, the words that name it, and the sections that teach
it. The answer is checked before anything is kept: every section cited must be one it was
shown, a topic with no section must say it is general knowledge, the prerequisites must be
known topics without a cycle, and near-duplicate topics are merged. The map is then stored as
a proposal for his OK.

Without a live model the map is made from the headings themselves (origin "headings"): one
topic per distinct section heading, in source order, with no prerequisites, so he still gets
a usable outline he can mark up.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime

from assistant.agent import jobs as agent_jobs
from assistant.agent.policies import squash
from assistant.core.clock import FrozenClock, stamp
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.maps.seeds import MAX_NODES, MIN_NODES, check_graph
from assistant.maps.service import insert_map
from assistant.retrieval.diversity import jaccard, shingles
from assistant.sources.service import VISIBLE_IN_WORKSPACE

BUILD_JOB = "map.build"
MAX_SECTIONS = 80
OPENING_CHARS = 240
DUPLICATE = 0.8


def enqueue_build(jobs, ctx, workspace_id: str, subject: str, request_id: str,
                  source_ids: list[str] | None = None) -> dict:  # fmt: skip
    subject = " ".join((subject or "").split())[:200]
    if not subject:
        raise DomainError("invalid", "Say what subject the map is for.")
    job = jobs.enqueue(
        ctx, workspace_id, BUILD_JOB, {"subject": subject, "source_ids": source_ids or []},
        f"map-build:{request_id}",
    )  # fmt: skip
    return {"job_id": job.id, "state": job.state}


def outline(conn: sqlite3.Connection, ctx, workspace_id: str, source_ids: list[str]) -> list:
    """Each section of the workspace's sources (or the ones named): its location, heading and
    opening words, in source order."""
    sql = (
        "SELECT c.source_id, c.location_id, c.heading, c.text, s.name AS title"
        " FROM source_chunks c JOIN sources s ON s.id = c.source_id"
        " WHERE s.owner_id = ? AND s.state = 'active' AND c.revision_id = s.current_revision_id"
        " AND " + VISIBLE_IN_WORKSPACE
    )
    args: list = [ctx.owner_id, workspace_id, workspace_id]
    if source_ids:
        sql += f" AND s.id IN ({','.join('?' * len(source_ids))})"
        args += source_ids
    sql += " ORDER BY s.created_at, c.rowid"
    out, seen = [], set()
    for r in conn.execute(sql, args):
        heading = " ".join((r["heading"] or "").split())
        key = (r["source_id"], heading.lower())
        if not heading or key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "source_id": r["source_id"],
                "location_id": r["location_id"],
                "heading": heading[:160],
                "title": r["title"],
                "opening": squash(r["text"])[:OPENING_CHARS],
            }
        )
        if len(out) >= MAX_SECTIONS:
            break
    return out


def slug(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.lower()))[:60] or "topic"


def from_headings(sections: list[dict]) -> list[dict]:
    """The no-model map: one topic per distinct heading, in source order."""
    nodes, keys = [], set()
    for s in sections:
        key = slug(s["heading"])
        if key in keys:
            continue
        keys.add(key)
        nodes.append(
            {
                "key": key,
                "title": s["heading"],
                "why": f"A section of {s['title']}.",
                "needs": [],
                "match": [s["heading"]],
                "resources": [_location(s)],
            }
        )
        if len(nodes) >= MAX_NODES:
            break
    return nodes


def merge_duplicates(nodes: list[dict]) -> list[dict]:
    """Drop topics whose titles nearly repeat an earlier one; their prerequisites, words and
    resources move to the topic kept."""
    kept: list[dict] = []
    renamed: dict[str, str] = {}
    for n in nodes:
        same = next(
            (k for k in kept if jaccard(shingles(k["title"].lower()), shingles(n["title"].lower()))
             >= DUPLICATE),
            None,
        )  # fmt: skip
        if same is None:
            kept.append({**n, "needs": list(n.get("needs", []))})
            continue
        renamed[n["key"]] = same["key"]
        same["needs"] += [x for x in n.get("needs", []) if x not in same["needs"]]
        same["match"] = list(dict.fromkeys(same.get("match", []) + n.get("match", [])))
        same["resources"] = same.get("resources", []) + n.get("resources", [])
    for n in kept:
        n["needs"] = list(
            dict.fromkeys(renamed.get(x, x) for x in n["needs"] if renamed.get(x, x) != n["key"])
        )
    return kept


def _location(s: dict) -> dict:
    return {
        "kind": "location",
        "source_id": s["source_id"],
        "location_id": s["location_id"],
        "title": s["title"],
        "label": s["heading"],
    }


def _message(subject: str, sections: list[dict], goals: list[str]) -> str:
    lines = [f"Subject: {subject}"]
    if goals:
        lines.append("His goals in this workspace: " + "; ".join(goals))
    lines.append("Sections of his sources (cite them by source_id and location_id):")
    for s in sections:
        lines.append(
            f'<section source_id="{s["source_id"]}" location_id="{s["location_id"]}">'
            f"{s['title']} / {s['heading']}: {s['opening']}</section>"
        )
    return "\n".join(lines)


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db = runtime.service.db
    subject = job.payload["subject"]
    with db.read() as conn:
        sections = outline(conn, job.ctx, job.workspace_id, job.payload.get("source_ids") or [])
        goals = [
            r["title"]
            for r in conn.execute(
                "SELECT title FROM goals WHERE owner_id = ? AND workspace_id = ?"
                " AND state = 'active' AND personal = 0",
                (job.owner_id, job.workspace_id),
            )
        ]
    by_location = {(s["source_id"], s["location_id"]): s for s in sections}
    result = await agent_jobs.call_policy(
        job,
        runtime,
        "map_outline",
        _message(subject, sections, goals),
        inputs={"locations": list(by_location)},
    )
    if result is None:
        nodes = from_headings(sections)
        if len(nodes) < MIN_NODES:
            return {"skipped": "not_enough_material", "sections": len(sections)}
        return {"title": subject, "summary": f"Made from the headings of your sources about"
                f" {subject}.", "nodes": nodes, "origin": "headings",
                "at": stamp(runtime.service.clock.now())}  # fmt: skip
    nodes = []
    for n in result.data["nodes"]:
        resources = [
            _location(by_location[(loc["source_id"], loc["location_id"])])
            for loc in n["locations"]
        ]
        nodes.append(
            {
                "key": n["key"],
                "title": n["title"],
                "why": n["why"],
                "needs": n["needs"],
                "match": n["match"],
                "general": not resources,
                "resources": resources,
            }
        )
    nodes = merge_duplicates(nodes)
    problems = check_graph(nodes)
    if problems:
        return {"skipped": "rejected", "problem": "; ".join(problems)}
    return {
        "title": result.data["title"] or subject,
        "summary": result.data["summary"],
        "nodes": nodes,
        "origin": "built",
        "at": stamp(runtime.service.clock.now()),
    }


def _publish(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if "nodes" not in result:
            return
        clock = FrozenClock(datetime.fromisoformat(result.pop("at")))
        result["map_id"] = insert_map(
            conn, job.ctx, clock, job.workspace_id, result["title"], result["summary"],
            result.pop("nodes"), origin=result["origin"], job_id=job.id,
        )  # fmt: skip

    return publish


register(BUILD_JOB, Handler(run=_run, publish=_publish))
