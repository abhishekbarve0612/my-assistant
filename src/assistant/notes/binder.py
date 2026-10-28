"""The binder: a workspace's notes made from sources, arranged the way a teacher arranges a unit.

Notes are linked when one builds on another (its "builds on" names the other's title or
headings) or when they share several glossary terms. The links give a suggested reading
order and a map. Each note shows its reading time, difficulty, how its recall questions are
going, and whether it changed since the owner last read it. The glossary is merged across
notes, so a term defined in two notes is one entry that names both.
"""

from __future__ import annotations

import html
import json
from collections import defaultdict

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.library.service import note_is_live
from assistant.notes.points import words
from assistant.notes.render import Citations, block_html

DIFFICULTY_ORDER = {"easy": 0, "medium": 1, "hard": 2}
SHARED_TERMS = 2  # glossary terms two notes share before they count as related
BUILDS_ON_MATCH = 0.6  # share of a "builds on" item's words found in another note
MAP_NOTES = 12


def _notes(conn, ctx: OwnerContext, workspace_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT n.id, n.title, n.current_revision_id, b.spec_json, b.report_json,"
        " b.created_at AS built_at, r.revision_id AS read_revision, r.read_at"
        " FROM library_nodes n"
        " JOIN note_builds b ON b.note_id = n.id AND b.created_at = ("
        "   SELECT MAX(created_at) FROM note_builds WHERE note_id = n.id)"
        " LEFT JOIN note_reads r ON r.note_id = n.id"
        " WHERE n.owner_id = ? AND n.workspace_id = ? AND n.trashed_at IS NULL"
        " GROUP BY n.id ORDER BY n.created_at",
        (ctx.owner_id, workspace_id),
    ).fetchall()
    out = []
    for row in rows:
        if not note_is_live(conn, row["id"]):
            continue
        spec = json.loads(row["spec_json"])
        out.append(
            {
                "id": row["id"],
                "title": row["title"],
                "href": f"/library/notes/{row['id']}",
                "minutes": spec.get("minutes"),
                "difficulty": spec.get("difficulty"),
                "summary": spec.get("summary", ""),
                "builds_on": spec.get("builds_on", []),
                "sections": [s["heading"] for s in spec.get("sections", [])],
                "made_by": json.loads(row["report_json"]).get("made_by", "model"),
                "built_at": row["built_at"],
                "read_at": row["read_at"],
                "new_since_read": row["read_at"] is not None
                and row["read_revision"] != row["current_revision_id"],
                "unread": row["read_at"] is None,
                "_glossary": spec.get("glossary", []),
            }
        )
    return out


def _progress(conn, ctx: OwnerContext, note_ids: list[str]) -> dict[str, dict]:
    found = {nid: {"proposed": 0, "active": 0, "reviews": 0} for nid in note_ids}
    if not note_ids:
        return found
    marks = ",".join("?" * len(note_ids))
    rows = conn.execute(
        "SELECT json_extract(i.origin_json, '$.id') AS note_id, i.state,"
        " COUNT(DISTINCT i.id) AS items, COUNT(r.id) AS reviews"
        " FROM recall_items i LEFT JOIN recall_reviews r ON r.item_id = i.id"
        " WHERE i.owner_id = ? AND json_extract(i.origin_json, '$.kind') = 'study_guide'"
        f" AND json_extract(i.origin_json, '$.id') IN ({marks}) AND i.state != 'dismissed'"
        " GROUP BY note_id, i.state",
        (ctx.owner_id, *note_ids),
    ).fetchall()
    for row in rows:
        entry = found[row["note_id"]]
        entry[row["state"]] += row["items"]
        entry["reviews"] += row["reviews"]
    return found


def _links(notes: list[dict]) -> list[dict]:
    """(from, to, why): `from` is read before `to`."""
    terms = {n["id"]: {g["term"].lower() for g in n["_glossary"]} for n in notes}
    vocab = {n["id"]: words(" ".join([n["title"], *n["sections"]])) for n in notes}
    links: dict[tuple[str, str], str] = {}
    for later in notes:
        for item in later["builds_on"]:
            wanted = words(item)
            for earlier in notes:
                if earlier["id"] == later["id"] or not wanted:
                    continue
                if len(wanted & vocab[earlier["id"]]) / len(wanted) >= BUILDS_ON_MATCH:
                    links[(earlier["id"], later["id"])] = f"builds on {item}"
    for i, a in enumerate(notes):
        for b in notes[i + 1 :]:
            shared = terms[a["id"]] & terms[b["id"]]
            pair = (a["id"], b["id"])
            if len(shared) >= SHARED_TERMS and pair not in links and pair[::-1] not in links:
                links[pair] = "shares " + ", ".join(sorted(shared)[:3])
    return [{"from": f, "to": t, "why": why} for (f, t), why in links.items()]


def _order(notes: list[dict], links: list[dict]) -> list[str]:
    """Notes something builds on come first; otherwise easier and shorter first."""
    before = defaultdict(set)
    for link in links:
        if not link["why"].startswith("shares"):
            before[link["to"]].add(link["from"])
    key = {n["id"]: (DIFFICULTY_ORDER.get(n["difficulty"], 1), n["minutes"] or 0, n["title"])
           for n in notes}  # fmt: skip
    left, order = {n["id"] for n in notes}, []
    while left:
        ready = [n for n in left if not (before[n] & left)] or list(left)  # a cycle: just pick
        nxt = min(ready, key=key.__getitem__)
        order.append(nxt)
        left.remove(nxt)
    return order


def _glossary(notes: list[dict]) -> list[dict]:
    merged: dict[str, dict] = {}
    for note in notes:
        for entry in note["_glossary"]:
            item = merged.setdefault(
                entry["term"].lower(),
                {"term": entry["term"], "meaning": entry["meaning"], "notes": []},  # fmt: skip
            )
            if note["id"] not in item["notes"]:
                item["notes"].append(note["id"])
    return sorted(merged.values(), key=lambda g: g["term"].lower())


def binder(db: Database, ctx: OwnerContext, workspace_id: str) -> dict:
    with db.read() as conn:
        found = conn.execute(
            "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ?", (workspace_id, ctx.owner_id)
        ).fetchone()
        if found is None:
            raise DomainError("not_found", "That workspace was not found.")
        notes = _notes(conn, ctx, workspace_id)
        progress = _progress(conn, ctx, [n["id"] for n in notes])
    links = _links(notes)
    order = _order(notes, links)
    glossary = _glossary(notes)
    by_id = {n["id"]: n for n in notes}
    for note in notes:
        note["recall"] = progress[note["id"]]
        note.pop("_glossary")
    return {
        "notes": [by_id[i] for i in order],
        "links": links,
        "glossary": glossary,
        "total_minutes": sum(n["minutes"] or 0 for n in notes),
    }


def mark_read(db: Database, clock: Clock, ctx: OwnerContext, note_id: str) -> dict:
    """The owner read this note as it is now."""
    with db.write() as conn:
        row = conn.execute(
            "SELECT current_revision_id FROM library_nodes WHERE id = ? AND owner_id = ?",
            (note_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise DomainError("not_found", "That note was not found.")
        now = stamp(clock.now())
        conn.execute(
            "INSERT INTO note_reads (owner_id, note_id, revision_id, read_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (note_id) DO UPDATE SET revision_id = excluded.revision_id,"
            " read_at = excluded.read_at",
            (ctx.owner_id, note_id, row["current_revision_id"], now),
        )
    return {"note_id": note_id, "revision": row["current_revision_id"], "read_at": now}


def page(data: dict, title: str, style: str = "hand") -> str:
    """The binder as a page: the unit map, the reading order, and the shared glossary."""
    notes = data["notes"]
    out = [f"<h1>{html.escape(title)}</h1>"]
    out.append(
        f'<p class="note-meta">{len(notes)} notes · about {data["total_minutes"]} min'
        " of reading</p>"
    )
    shown = notes[:MAP_NOTES]
    ids = {n["id"]: f"n{i}" for i, n in enumerate(shown)}
    edges = [
        {"from": ids[link["from"]], "to": ids[link["to"]], "label": ""}
        for link in data["links"]
        if link["from"] in ids and link["to"] in ids
    ]
    if len(shown) >= 2:
        figure = {"type": "figure", "variant": "flow", "title": "Unit map", "text": "",
                  "answer": "", "items": [], "rows": [], "edges": edges,
                  "nodes": [{"id": ids[n["id"]], "label": n["title"][:60],
                             "sub": f"{n['minutes'] or '?'} min · {n['difficulty'] or ''}"}
                            for n in shown]}  # fmt: skip
        out.append(block_html(figure, Citations({}), style))
    out.append("<h2>Reading order</h2><ol>")
    for note in notes:
        flags = []
        if note["unread"]:
            flags.append("not read yet")
        elif note["new_since_read"]:
            flags.append("new since you read it")
        recall = note["recall"]
        if recall["active"] or recall["proposed"]:
            flags.append(f"{recall['active']} recall questions, {recall['reviews']} reviews")
        meta = " · ".join([f"{note['minutes'] or '?'} min", note["difficulty"] or "", *flags])
        out.append(
            f"<li><strong>{html.escape(note['title'])}</strong>"
            f' <span class="src-where">{html.escape(meta)}</span>'
            f"<br>{html.escape(note['summary'])}</li>"
        )
    out.append("</ol>")
    if data["glossary"]:
        titles = {n["id"]: n["title"] for n in notes}
        out.append("<h2>Glossary</h2><dl>")
        for entry in data["glossary"]:
            where = ", ".join(titles[i] for i in entry["notes"] if i in titles)
            out.append(
                f"<dt>{html.escape(entry['term'])}</dt><dd>{html.escape(entry['meaning'])}"
                f' <span class="src-where">({html.escape(where)})</span></dd>'
            )
        out.append("</dl>")
    return "\n".join(out)
