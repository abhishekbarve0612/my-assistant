"""Break this down (map-from-a-goal plan): the next level under one topic, when he gets there.

A map starts with its first two or three levels. "Break this down" on a topic asks the
map_expand policy for the topics under it, with his optional instruction ("go deep on
consumer groups", "only what interviews ask"). The answer is checked like a map: new keys
unique and not already in the map, prerequisites and related topics that exist, no cycle,
and the topic's own ancestors never needed. It is kept as a proposal on the topic; only his
OK adds it to the map, under the topic, one level deeper.

Without a live model, the sections of his sources that name the topic become the topics
under it, one per heading; with fewer than two, the breakdown says it needs a live model.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid

from assistant.agent import jobs as agent_jobs
from assistant.agent.policies import OutputRejected
from assistant.continuity.scope import not_found
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.maps.builder import _location, outline, slug
from assistant.maps.seeds import MAX_CHILDREN, MAX_DEPTH, MAX_TOTAL, check_graph
from assistant.maps.service import add_nodes, breakdown_json, map_shape, match_score, relink

EXPAND_JOB = "map.expand"
MAX_INSTRUCTION = 500
KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")


def expand_problems(data: dict, inputs: dict) -> list[str]:
    """map_expand checks: inputs {keys: the map's keys, above: the topic and what it sits
    under, shape: the map as check_graph takes it, under: the topic's key}."""
    problems: list[str] = []
    existing = set(inputs["keys"])
    new = [c["key"] for c in data["children"]]
    for i, c in enumerate(data["children"]):
        if not KEY.fullmatch(c["key"]):
            problems.append(f"children[{i}].key is not lowercase words joined by hyphens")
        if c["key"] in existing:
            problems.append(f"children[{i}].key {c['key']} is already in the map")
        for other in c["related"]:
            if other not in existing and other not in new:
                problems.append(f"children[{i}] is related to {other}, which is not a topic")
        for need in c["needs"]:
            if need in inputs["above"]:
                problems.append(f"children[{i}] needs {need}, which it sits under")
    if not problems:
        shape = [dict(n) for n in inputs["shape"]] + [
            {"key": c["key"], "parent": inputs["under"], "needs": c["needs"]}
            for c in data["children"]
        ]
        problems += check_graph(shape, most=MAX_TOTAL)
    return problems


class Breakdowns:
    def __init__(self, db: Database, clock: Clock, jobs) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    def start(self, ctx: OwnerContext, node_id: str, instruction: str, request_id: str) -> dict:
        """Ask for the topics under this one. The answer waits on the topic for his OK."""
        instruction = " ".join((instruction or "").split())
        if len(instruction) > MAX_INSTRUCTION:
            raise DomainError(
                "invalid", f"Keep the instruction under {MAX_INSTRUCTION} characters."
            )

        def mutation(conn: sqlite3.Connection) -> dict:
            node = _node(conn, ctx, node_id)
            if node["depth"] + 1 >= MAX_DEPTH:
                raise DomainError(
                    "invalid", f"A map goes {MAX_DEPTH} levels deep at most; this is the last."
                )
            under = conn.execute(
                "SELECT COUNT(*) FROM map_nodes WHERE parent_id = ?", (node_id,)
            ).fetchone()[0]
            if under:
                raise DomainError("conflict", "This topic is already broken down.")
            total = conn.execute(
                "SELECT COUNT(*) FROM map_nodes WHERE map_id = ?", (node["map_id"],)
            ).fetchone()[0]
            if total + 2 > MAX_TOTAL:
                raise DomainError("invalid", f"A map holds {MAX_TOTAL} topics at most.")
            now = stamp(self.clock.now())
            breakdown_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO map_breakdowns (id, owner_id, map_id, node_id, instruction, state,"
                " request_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'building', ?, ?, ?)",
                (breakdown_id, ctx.owner_id, node["map_id"], node_id, instruction, request_id,
                 now, now),
            )  # fmt: skip
            return {"id": breakdown_id, "workspace_id": node["workspace_id"]}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "map.breakdown",
                {"node": node_id, "instruction": instruction}, mutation, self.clock,
            )  # fmt: skip
        job = self.jobs.enqueue(
            ctx, made["workspace_id"], EXPAND_JOB, {"breakdown_id": made["id"]},
            f"map-expand:{request_id}",
        )  # fmt: skip
        with self.db.write() as conn:
            conn.execute(
                "UPDATE map_breakdowns SET job_id = ? WHERE id = ? AND job_id IS NULL",
                (job.id, made["id"]),
            )
        return self.get(ctx, made["id"])

    def get(self, ctx: OwnerContext, breakdown_id: str) -> dict:
        with self.db.read() as conn:
            return breakdown_json(_row(conn, ctx, breakdown_id))

    def accept(self, ctx: OwnerContext, breakdown_id: str, request_id: str) -> dict:
        """Add the proposed topics under the topic, one level deeper."""

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _row(conn, ctx, breakdown_id)
            if row["state"] == "accepted":
                return {}
            if row["state"] != "proposed":
                raise DomainError("conflict", "Only a proposed breakdown can be added.")
            if conn.execute(
                "SELECT 1 FROM map_nodes WHERE parent_id = ?", (row["node_id"],)
            ).fetchone():
                raise DomainError("conflict", "This topic is already broken down.")
            children = json.loads(row["children_json"])
            for c in children:
                c["parent"] = c.get("parent") or None
            add_nodes(conn, ctx, row["map_id"], children, under=row["node_id"])
            now = stamp(self.clock.now())
            conn.execute(
                "UPDATE map_breakdowns SET state = 'accepted', updated_at = ? WHERE id = ?",
                (now, breakdown_id),
            )
            conn.execute(
                "UPDATE learning_maps SET updated_at = ? WHERE id = ?", (now, row["map_id"])
            )
            state = conn.execute(
                "SELECT state FROM learning_maps WHERE id = ?", (row["map_id"],)
            ).fetchone()["state"]
            if state == "active":
                relink(conn, ctx, self.clock, row["map_id"])
            return {}

        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "map.breakdown.accept", {"id": breakdown_id}, mutation,
                self.clock,
            )  # fmt: skip
        return self.get(ctx, breakdown_id)

    def dismiss(self, ctx: OwnerContext, breakdown_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = _row(conn, ctx, breakdown_id)
            if row["state"] in ("proposed", "failed", "building"):
                conn.execute(
                    "UPDATE map_breakdowns SET state = 'dismissed', updated_at = ? WHERE id = ?",
                    (stamp(self.clock.now()), breakdown_id),
                )
            return {}

        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "map.breakdown.dismiss", {"id": breakdown_id}, mutation,
                self.clock,
            )  # fmt: skip
        return self.get(ctx, breakdown_id)


def _row(conn: sqlite3.Connection, ctx: OwnerContext, breakdown_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM map_breakdowns WHERE id = ? AND owner_id = ?", (breakdown_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("breakdown")
    return row


def _node(conn: sqlite3.Connection, ctx: OwnerContext, node_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT n.*, m.workspace_id, m.title AS map_title FROM map_nodes n"
        " JOIN learning_maps m ON m.id = n.map_id WHERE n.id = ? AND n.owner_id = ?",
        (node_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise not_found("topic")
    return row


def _message(row: sqlite3.Row, node: sqlite3.Row, shape: list[dict], titles: dict[str, str],
             above: list[str]) -> str:  # fmt: skip
    path = " > ".join([titles[k] for k in reversed(above[1:])] + [node["title"]])
    siblings = [
        titles[n["key"]] for n in shape
        if n["parent"] == next((x["parent"] for x in shape if x["key"] == node["key"]), None)
        and n["key"] != node["key"]
    ]  # fmt: skip
    lines = [
        f"Map: {node['map_title']}",
        f"Break down: {node['title']} ({path})",
        f"Why it matters: {node['why']}",
    ]
    if siblings:
        lines.append("Beside it (leave these out): " + "; ".join(siblings[:20]))
    if row["instruction"]:
        lines.append(f"His instruction: {row['instruction']}")
    lines.append("The map's topics, by key (for needs and related):")
    lines += [f"- {n['key']}: {titles[n['key']]}" for n in shape]
    return "\n".join(lines)


def _from_headings(job: Job, conn: sqlite3.Connection, node: sqlite3.Row,
                   existing: set[str]) -> list[dict]:  # fmt: skip
    words = json.loads(node["match_json"]) + [node["title"]]
    out, keys = [], set(existing)
    for s in outline(conn, job.ctx, job.workspace_id, []):
        if not match_score(words, f"{s['title']} {s['heading']} {s['opening']}"):
            continue
        if match_score([node["title"]], s["heading"]) == len(node["title"].strip()):
            continue  # the section that is the topic itself
        key = slug(s["heading"])
        if key in keys:
            continue
        keys.add(key)
        out.append(
            {
                "key": key,
                "title": s["heading"],
                "why": f"A section of {s['title']}.",
                "needs": [],
                "related": [],
                "match": [s["heading"].lower()],
                "resources": [_location(s)],
            }
        )
        if len(out) >= MAX_CHILDREN:
            break
    return out


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db = runtime.service.db
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM map_breakdowns WHERE id = ? AND owner_id = ?",
            (job.payload["breakdown_id"], job.owner_id),
        ).fetchone()
        if row is None or row["state"] != "building":
            return {"skipped": "not_building"}
        node = _node(conn, job.ctx, row["node_id"])
        shape = map_shape(conn, row["map_id"])
        titles = {
            r["key"]: r["title"]
            for r in conn.execute(
                "SELECT key, title FROM map_nodes WHERE map_id = ?", (row["map_id"],)
            )  # fmt: skip
        }
        parent = {n["key"]: n["parent"] for n in shape}
        above, up = [node["key"]], parent.get(node["key"])
        while up and up not in above:
            above.append(up)
            up = parent.get(up)
        fallback = _from_headings(job, conn, node, set(titles))
    shape = [{"key": n["key"], "parent": n["parent"], "needs": n["needs"]} for n in shape]
    at = stamp(runtime.service.clock.now())
    try:
        result = await agent_jobs.call_policy(
            job,
            runtime,
            "map_expand",
            _message(row, node, shape, titles, above),
            inputs={"keys": list(titles), "above": above, "shape": shape, "under": node["key"]},
        )
    except OutputRejected:
        return {"breakdown_id": row["id"], "failed": "rejected", "at": at}
    if result is None:
        if len(fallback) < 2:
            return {"breakdown_id": row["id"], "failed": "needs_model", "at": at}
        return {"breakdown_id": row["id"], "children": fallback, "made_by": "headings", "at": at}
    children = [
        {
            "key": c["key"],
            "title": c["title"],
            "why": c["why"],
            "needs": c["needs"],
            "related": c["related"],
            "match": c["match"],
            "general": True,
            "resources": [],
        }
        for c in result.data["children"]
    ]
    return {"breakdown_id": row["id"], "children": children, "made_by": "model", "at": at}


FAILED = {
    "needs_model": "Breaking a topic down needs a live model, and none is set up (demo mode)."
    " Your sources have too little on this topic to make it from their headings.",
    "rejected": "The model's breakdown didn't pass the map's checks. Try again, perhaps with"
    " an instruction.",
}


def _publish(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if "breakdown_id" not in result:
            return
        now = result.pop("at")
        if "children" in result:
            conn.execute(
                "UPDATE map_breakdowns SET state = 'proposed', children_json = ?, updated_at = ?"
                " WHERE id = ? AND state = 'building'",
                (json.dumps(result["children"], ensure_ascii=False), now, result["breakdown_id"]),
            )
        else:
            conn.execute(
                "UPDATE map_breakdowns SET state = 'failed', problem = ?, updated_at = ?"
                " WHERE id = ? AND state = 'building'",
                (FAILED.get(result["failed"], result["failed"]), now, result["breakdown_id"]),
            )

    return publish


register(EXPAND_JOB, Handler(run=_run, publish=_publish))
