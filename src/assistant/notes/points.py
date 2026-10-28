"""Reading sources into points: what a teacher would underline, each with its exact quote.

Every chunk is read once (on the light tier) into points: a claim, a word-for-word quote, a
type and an importance. A point whose quote is not in its chunk is dropped by the policy's
check, so every point that reaches a note is grounded. Points are kept per chunk revision,
so a later note, or a re-run, reuses them without paying again.

Then the points from all sources are merged where they say the same thing (the stronger
point keeps the other's quote as a second source), and each is looked up in the owner's own
notes, so a note can say "you already have this in Sharding" instead of teaching it again.
"""

from __future__ import annotations

import json
import re

from assistant.agent import jobs as agent_jobs
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import JobRuntime
from assistant.jobs.service import Job
from assistant.retrieval.service import RetrievalService
from assistant.sources.html import own_heading

POINTS_VERSION = 1
BATCH_CHARS = 7_000
SAME_CLAIM = 0.75  # content-word overlap at which two claims say the same thing
KNOWN_OVERLAP = 0.6  # share of a claim's words found in one of the owner's notes
MAX_LOOKUPS = 80
_WORD = re.compile(r"[a-z0-9][a-z0-9_+#.-]*")
STOP = frozenset(
    "a an and are as at be by can for from has have how if in into is it its of on or so"
    " that the their them then there these this to was were what when which while who why"
    " will with you your not no but also than more most less very just only each every one"
    " two may might should would could does do did".split()
)


def words(text: str) -> set[str]:
    return {w.strip(".") for w in _WORD.findall(text.lower())} - STOP


def chunk_key(chunk: dict) -> str:
    return f"{chunk['revision']}:{chunk['location_id']}"


def _batches(material: list[dict]) -> list[list[dict]]:
    """Chunks of one source together, up to BATCH_CHARS a call."""
    out: list[list[dict]] = []
    for chunk in material:
        last = out[-1] if out else None
        same = last and last[0]["source_id"] == chunk["source_id"]
        size = sum(len(c["text"]) for c in last) if last else 0
        if same and size + len(chunk["text"]) <= BATCH_CHARS:
            last.append(chunk)
        else:
            out.append([chunk])
    return out


def _message(batch: list[dict]) -> str:
    title = batch[0].get("title") or "Source"
    parts = [f"Source: {title}"]
    for chunk in batch:
        parts.append(
            f'<section location_id="{chunk["location_id"]}"'
            f" heading={json.dumps(chunk.get('heading') or '', ensure_ascii=False)}>\n"
            f"{chunk['text']}\n</section>"
        )
    return "\n\n".join(parts)


def cached(db: Database, ctx: OwnerContext, keys: list[str]) -> dict[str, list[dict]]:
    if not keys:
        return {}
    found: dict[str, list[dict]] = {}
    revisions = sorted({key.split(":", 1)[0] for key in keys})
    wanted = set(keys)
    with db.read() as conn:
        for start in range(0, len(revisions), 500):
            part = revisions[start : start + 500]
            marks = ",".join("?" * len(part))
            rows = conn.execute(
                "SELECT revision_id, location_id, points_json FROM note_points"
                f" WHERE owner_id = ? AND version = ? AND revision_id IN ({marks})",
                (ctx.owner_id, POINTS_VERSION, *part),
            ).fetchall()
            for r in rows:
                key = f"{r['revision_id']}:{r['location_id']}"
                if key in wanted:
                    found[key] = json.loads(r["points_json"])
    return found


def _remember(db: Database, ctx: OwnerContext, now: str, by_key: dict[str, list[dict]]) -> None:
    with db.write() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO note_points (owner_id, revision_id, location_id, version,"
            " points_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (ctx.owner_id, *key.split(":", 1), POINTS_VERSION, json.dumps(points), now)
                for key, points in by_key.items()
            ],
        )


async def read_points(job: Job, runtime: JobRuntime, material: list[dict]):
    """Points for every chunk, in reading order, as {id, ...}. None in demo mode;
    "cancelled" when the owner cancelled between calls."""
    db = runtime.service.db
    known = cached(db, job.ctx, [chunk_key(c) for c in material])
    todo = [c for c in material if chunk_key(c) not in known]
    for n, batch in enumerate(_batches(todo), start=1):
        if runtime.service.get(job.ctx, job.id).state == "cancelled":
            return "cancelled"
        result = await agent_jobs.call_policy(
            job,
            runtime,
            "note_points",
            _message(batch),
            inputs={"sections": {c["location_id"]: c["text"] for c in batch}},
            name_suffix=str(n),
        )
        if result is None:
            return None
        by_key: dict[str, list[dict]] = {chunk_key(c): [] for c in batch}
        keys = {c["location_id"]: chunk_key(c) for c in batch}
        for point in result.data["points"]:
            by_key[keys[point["location_id"]]].append(point)
        _remember(db, job.ctx, stamp(runtime.service.clock.now()), by_key)
        known.update(by_key)
    return number(material, known)


def number(material: list[dict], by_key: dict[str, list[dict]]) -> list[dict]:
    points: list[dict] = []
    for chunk in material:
        for raw in by_key.get(chunk_key(chunk), []):
            points.append(
                {
                    "id": f"p{len(points) + 1}",
                    "source_id": chunk["source_id"],
                    "revision": chunk["revision"],
                    "location_id": chunk["location_id"],
                    "heading": chunk.get("heading") or "",
                    "title": chunk.get("title") or "",
                    "page": chunk.get("page"),
                    "quote": raw["quote"],
                    "claim": raw["claim"],
                    "type": raw["type"],
                    "importance": int(raw["importance"]),
                    "also": [],
                    "known": None,
                }
            )
    return points


def merge_repeats(points: list[dict]) -> list[dict]:
    """One point per idea: a claim another point already makes joins it as a second quote,
    and an idea that several sources make counts as more important."""
    kept: list[dict] = []
    held: list[set[str]] = []
    for point in sorted(points, key=lambda p: -p["importance"]):
        mine = words(point["claim"])
        match = None
        for i, other in enumerate(held):
            if mine and other and len(mine & other) / len(mine | other) >= SAME_CLAIM:
                match = kept[i]
                break
        if match is None:
            kept.append(point)
            held.append(mine)
            continue
        match["also"].append(
            {k: point[k] for k in ("source_id", "location_id", "quote", "title", "heading")}
        )
        if point["source_id"] != match["source_id"]:
            match["importance"] = min(3, match["importance"] + 1)
    order = {p["id"]: i for i, p in enumerate(points)}
    return sorted(kept, key=lambda p: order[p["id"]])


def web_notes_sources(db: Database, ctx: OwnerContext) -> set[str]:
    """Sources read from the owner's Web Notes library: their own notes, not material."""
    with db.read() as conn:
        rows = conn.execute(
            "SELECT s.id FROM sources s JOIN source_folders f ON f.id = s.folder_id"
            " WHERE s.owner_id = ? AND f.kind = 'web_notes' AND s.state = 'active'",
            (ctx.owner_id,),
        ).fetchall()
    return {r["id"] for r in rows}


def mark_known(
    db: Database,
    clock,
    ctx: OwnerContext,
    workspace_id: str,
    points: list[dict],
    material_ids: set[str],
    only_note: str | None = None,
) -> None:
    """Note on each important point where the owner's own notes already say it. With
    `only_note`, only that note counts (updating it with what is new)."""
    retrieval = RetrievalService(db, clock)
    own = web_notes_sources(db, ctx) - material_ids
    looked = 0
    for point in sorted(points, key=lambda p: -p["importance"]):
        if looked >= MAX_LOOKUPS:
            break
        if point["importance"] < 2 and only_note is None:
            continue
        looked += 1
        mine = words(point["claim"])
        if not mine:
            continue
        try:
            hits = retrieval.search(ctx, workspace_id, point["claim"], limit=4)
        except DomainError:
            return
        for hit in hits:
            if only_note is not None:
                if hit.source_id != only_note:
                    continue
            elif hit.kind == "source" and hit.source_id not in own:
                continue
            if len(mine & words(hit.text)) / len(mine) >= KNOWN_OVERLAP:
                where = " › ".join(p for p in (hit.title, own_heading(hit.heading)) if p)
                point["known"] = {"where": where, "id": hit.source_id, "kind": hit.kind}
                break
