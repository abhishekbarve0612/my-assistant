"""Building a learning map (whole-app plan R3, map-from-a-goal plan), the way roadmap.sh turns
a subject into a roadmap. A map starts from one of three things:

    sources   the outline of his own sources (each section's heading and opening lines)
    goal      a goal in his words ("learn Kafka", "become a frontend developer"), no sources
    question  a question he couldn't answer: the map is what it needs underneath

The `map.build` job asks the map_outline policy for the topics in teaching order, nested
under a parent as deep as the subject needs (and as his optional instruction says): each with
a reason it matters, what it needs first, related topics elsewhere in the map, the words that
name it, and the sections that teach it. The answer is checked before anything is kept: every
section cited must be one it was shown, a topic with no section is general knowledge, parents
and prerequisites must be known topics without a cycle, and near-duplicate siblings are
merged. The map is then stored as a proposal for his OK. Deeper levels come later, one topic
at a time, from "Break this down" (breakdown.py).

Without a live model: a map from sources is made from the headings themselves (origin
"headings"), one topic per distinct section heading; a goal uses the starter map it names
most clearly; a question uses the starter-map topic it is about and everything that topic
needs. With nothing that fits, the job says it needs a live model.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime

from assistant.agent import jobs as agent_jobs
from assistant.agent.policies import OutputRejected, squash
from assistant.core.clock import FrozenClock, stamp
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.maps.seeds import MAX_NODES, MIN_NODES, check_graph, seeds
from assistant.maps.service import insert_map, match_score
from assistant.retrieval.diversity import jaccard, shingles
from assistant.sources.service import VISIBLE_IN_WORKSPACE

BUILD_JOB = "map.build"
MAX_SECTIONS = 80
OPENING_CHARS = 240
DUPLICATE = 0.8
MADE_FROM = ("sources", "goal", "question")
MAX_INSTRUCTION = 500
MAX_QUESTION = 1_000


def enqueue_build(jobs, ctx, workspace_id: str, subject: str, request_id: str,
                  source_ids: list[str] | None = None, made_from: str = "sources",
                  instruction: str = "") -> dict:  # fmt: skip
    if made_from not in MADE_FROM:
        raise DomainError("invalid", f"A map is made from one of {', '.join(MADE_FROM)}.")
    longest = MAX_QUESTION if made_from == "question" else 200
    subject = " ".join((subject or "").split())[:longest]
    if not subject:
        raise DomainError(
            "invalid",
            "Paste the question you couldn't answer." if made_from == "question"
            else "Say what the map is for.",
        )  # fmt: skip
    instruction = " ".join((instruction or "").split())
    if len(instruction) > MAX_INSTRUCTION:
        raise DomainError("invalid", f"Keep the instruction under {MAX_INSTRUCTION} characters.")
    job = jobs.enqueue(
        ctx, workspace_id, BUILD_JOB,
        {"subject": subject, "source_ids": source_ids or [], "made_from": made_from,
         "instruction": instruction},
        f"map-build:{request_id}",
    )  # fmt: skip
    return {"job_id": job.id, "state": job.state}


def best_seed(text: str) -> tuple[dict | None, str | None]:
    """The starter map a text names most clearly, and its topic that matches best (or None
    when the text names only the map as a whole). (None, None) when nothing fits."""
    best, best_key, score = None, None, 0
    for s in seeds().values():
        whole = match_score([s["title"], s["id"].replace("_", " ")], text)
        if whole > score:
            best, best_key, score = s, None, whole
        for n in s["nodes"]:
            found = match_score(n.get("match", []) + [n["title"]], text)
            if found > score:
                best, best_key, score = s, n["key"], found
    return best, best_key


def needed_for(seed: dict, key: str) -> list[dict]:
    """The topic and everything it needs, directly or not, in the seed's order."""
    by_key = {n["key"]: n for n in seed["nodes"]}
    wanted, todo = set(), [key]
    while todo:
        k = todo.pop()
        if k in wanted or k not in by_key:
            continue
        wanted.add(k)
        todo += by_key[k].get("needs", [])
    return [n for n in seed["nodes"] if n["key"] in wanted]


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
    """Drop topics whose titles nearly repeat an earlier one under the same parent; their
    prerequisites, related topics, words, resources and children move to the topic kept."""
    kept: list[dict] = []
    renamed: dict[str, str] = {}
    for n in nodes:
        same = next(
            (k for k in kept
             if (k.get("parent") or "") == (n.get("parent") or "")
             and jaccard(shingles(k["title"].lower()), shingles(n["title"].lower())) >= DUPLICATE),
            None,
        )  # fmt: skip
        if same is None:
            kept.append({**n, "needs": list(n.get("needs", [])),
                         "related": list(n.get("related", []))})  # fmt: skip
            continue
        renamed[n["key"]] = same["key"]
        same["needs"] += [x for x in n.get("needs", []) if x not in same["needs"]]
        same["related"] += [x for x in n.get("related", []) if x not in same["related"]]
        same["match"] = list(dict.fromkeys(same.get("match", []) + n.get("match", [])))
        same["resources"] = same.get("resources", []) + n.get("resources", [])
    for n in kept:
        key = n["key"]
        n["needs"] = list(
            dict.fromkeys(renamed.get(x, x) for x in n["needs"] if renamed.get(x, x) != key)
        )
        n["related"] = list(
            dict.fromkeys(renamed.get(x, x) for x in n["related"] if renamed.get(x, x) != key)
        )
        if n.get("parent"):
            n["parent"] = renamed.get(n["parent"], n["parent"])
    return kept


def _location(s: dict) -> dict:
    return {
        "kind": "location",
        "source_id": s["source_id"],
        "location_id": s["location_id"],
        "title": s["title"],
        "label": s["heading"],
    }


def _message(subject: str, sections: list[dict], goals: list[str], made_from: str = "sources",
             instruction: str = "") -> str:  # fmt: skip
    if made_from == "goal":
        lines = [f"His goal: {subject}"]
    elif made_from == "question":
        lines = [f"A question he couldn't answer: {subject}",
                 "Map what he needs to learn to answer it well."]  # fmt: skip
    else:
        lines = [f"Subject: {subject}"]
    if instruction:
        lines.append(f"His instruction for this map: {instruction}")
    if goals:
        lines.append("His goals in this workspace: " + "; ".join(goals))
    if not sections:
        lines.append("No sources were given: every topic is general knowledge, locations empty.")
        return "\n".join(lines)
    lines.append("Sections of his sources (cite them by source_id and location_id):")
    for s in sections:
        lines.append(
            f'<section source_id="{s["source_id"]}" location_id="{s["location_id"]}">'
            f"{s['title']} / {s['heading']}: {s['opening']}</section>"
        )
    return "\n".join(lines)


def _without_model(job: Job, runtime: JobRuntime, sections: list[dict]) -> dict:
    """The map when no live model is set up (see the module notes)."""
    subject, made_from = job.payload["subject"], job.payload.get("made_from", "sources")
    at = stamp(runtime.service.clock.now())
    if made_from == "sources":
        nodes = from_headings(sections)
        if len(nodes) < MIN_NODES:
            return {"skipped": "not_enough_material", "sections": len(sections)}
        return {"title": subject, "summary": f"Made from the headings of your sources about"
                f" {subject}.", "nodes": nodes, "origin": "headings", "at": at}  # fmt: skip
    found, key = best_seed(subject)
    if found is None:
        return {"skipped": "needs_model"}
    nodes = found["nodes"]
    title, summary = found["title"], found["summary"]
    if made_from == "question" and key is not None:
        part = needed_for(found, key)
        if len(part) >= MIN_NODES:
            topic = next(n["title"] for n in found["nodes"] if n["key"] == key)
            nodes, title = part, f"{found['title']}: up to {topic}"
            summary = f"What the question needs, from {found['title']}: {topic} and everything" \
                " it builds on."  # fmt: skip
    return {"title": title, "summary": summary, "nodes": nodes, "origin": "seed",
            "seed_id": found["id"], "at": at}  # fmt: skip


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db = runtime.service.db
    subject = job.payload["subject"]
    made_from = job.payload.get("made_from", "sources")
    instruction = job.payload.get("instruction", "")
    source_ids = job.payload.get("source_ids") or []
    with db.read() as conn:
        # A goal or a question starts from general knowledge unless sources are named.
        sections = (
            outline(conn, job.ctx, job.workspace_id, source_ids)
            if made_from == "sources" or source_ids
            else []
        )
        goals = [
            r["title"]
            for r in conn.execute(
                "SELECT title FROM goals WHERE owner_id = ? AND workspace_id = ?"
                " AND state = 'active' AND personal = 0",
                (job.owner_id, job.workspace_id),
            )
        ]
    by_location = {(s["source_id"], s["location_id"]): s for s in sections}
    try:
        result = await agent_jobs.call_policy(
            job,
            runtime,
            "map_outline",
            _message(subject, sections, goals, made_from, instruction),
            inputs={"locations": list(by_location)},
        )
    except OutputRejected as exc:
        return {"skipped": "rejected", "problem": str(exc)[:300]}
    if result is None:
        return _without_model(job, runtime, sections)
    nodes = []
    for n in result.data["nodes"]:
        resources = [
            _location(by_location[(loc["source_id"], loc["location_id"])]) for loc in n["locations"]
        ]
        nodes.append(
            {
                "key": n["key"],
                "title": n["title"],
                "why": n["why"],
                "parent": n.get("parent") or None,
                "needs": n["needs"],
                "related": n.get("related", []),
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
            seed_id=result.get("seed_id"), made_from=job.payload.get("made_from", "sources"),
            instruction=job.payload.get("instruction", ""),
        )  # fmt: skip

    return publish


register(BUILD_JOB, Handler(run=_run, publish=_publish))
