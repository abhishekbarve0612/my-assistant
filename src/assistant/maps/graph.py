"""The linked graph (map-from-a-goal plan, parts 3 and 4), like Obsidian's graph view.

Dots are a workspace's map topics (accepted maps), its notes, and the sources they come from.
Lines come only from what is already stored or written, never from a model:

    parent     a topic and a topic under it
    needs      a topic and what must come first
    related    two topics in different places in a map
    about      a note made for a topic
    mentions   a note whose text names a topic (its title, or one of its longer words)
    link       a [[link]] he typed in a note, to a note or a topic of that title; one that
               names nothing yet is a faint "missing" dot, as in Obsidian
    builds_on  a note that builds on another (the binder's links)
    cites      a note's sources, and a topic's own sources

The whole workspace, or the dots around one: `focus` keeps a dot and its neighbours, for
the small graph beside a note or a topic.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3

from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.library.models import note_href
from assistant.library.service import note_is_live
from assistant.maps.service import MATCH_RELATED, match_score

LINK = re.compile(r"\[\[([^\[\]|#\n]{1,160})(?:#[^\[\]|\n]{0,160})?(?:\|([^\[\]\n]{1,160}))?\]\]")
TAG = re.compile(r"<[^>]+>")
MAX_MENTIONS = 6  # topics one note can mention in the graph
EDGE_KINDS = ("parent", "needs", "related", "about", "mentions", "link", "builds_on", "cites")


def plain(content: str, format_: str) -> str:
    text = TAG.sub(" ", content) if format_ == "html" else content
    return " ".join(html.unescape(text).split())


def typed_links(content: str) -> list[tuple[str, str]]:
    """[[Title]], [[Title|shown words]] and [[Title#heading]] in a note: (title, words)."""
    out = []
    for m in LINK.finditer(html.unescape(content)):
        title = " ".join(m.group(1).split())
        if title:
            out.append((title, " ".join((m.group(2) or title).split())))
    return out


def _name(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9+#]+", text.lower()))


def graph(db: Database, library, ctx: OwnerContext, workspace_id: str,
          focus: str | None = None, map_id: str | None = None) -> dict:  # fmt: skip
    with db.read() as conn:
        if (
            conn.execute(
                "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ?",
                (workspace_id, ctx.owner_id),
            ).fetchone()
            is None
        ):
            raise DomainError("not_found", "That workspace isn't available.")
        topics, edges = _topics(conn, ctx, workspace_id, map_id)
        built = _builds(conn, ctx, workspace_id)
        made_for = {
            (r["note_id"], r["node_id"])
            for r in conn.execute(
                "SELECT note_id, node_id FROM map_node_notes WHERE owner_id = ?", (ctx.owner_id,)
            )
        }
        sources = {
            r["id"]: r["name"]
            for r in conn.execute(
                "SELECT id, name FROM sources WHERE owner_id = ? AND state = 'active'",
                (ctx.owner_id,),
            )
        }
    notes = [n for n in library.current_notes(ctx, workspace_id)]
    nodes: dict[str, dict] = {f"t:{t['id']}": _topic_dot(t) for t in topics}
    for n in notes:
        nodes[f"n:{n['id']}"] = {
            "id": f"n:{n['id']}", "kind": "note", "label": n["title"],
            "note_id": n["id"], "href": note_href(n["id"]), "note_kind": n["kind"],
        }  # fmt: skip

    def add(a: str, b: str, kind: str, label: str = "") -> None:
        if a != b and a in nodes and b in nodes:
            edges.append({"source": a, "target": b, "kind": kind, **({"label": label} if label
                          else {})})  # fmt: skip

    note_by_name = {_name(n["title"]): n for n in notes}
    topic_by_name: dict[str, dict] = {}
    for t in topics:
        topic_by_name.setdefault(_name(t["title"]), t)
    for n in notes:
        me = f"n:{n['id']}"
        for _, node_id in (pair for pair in made_for if pair[0] == n["id"]):
            add(me, f"t:{node_id}", "about")
        # [[links]] he typed: a note of that title first, then a topic, else a missing dot.
        for title, words in typed_links(n["content"]):
            key = _name(title)
            if key in note_by_name:
                add(me, f"n:{note_by_name[key]['id']}", "link", words)
            elif key in topic_by_name:
                add(me, f"t:{topic_by_name[key]['id']}", "link", words)
            elif key:
                ghost = f"m:{key}"
                nodes.setdefault(ghost, {"id": ghost, "kind": "missing", "label": title})
                add(me, ghost, "link", words)
        text = plain(n["content"], n["format"])
        about = {pair[1] for pair in made_for if pair[0] == n["id"]}
        scored = []
        for t in topics:
            if t["id"] in about:
                continue
            words = [w for w in t["match"] + [t["title"]] if len(w.strip()) >= MATCH_RELATED]
            score = match_score(words, text)
            if score >= MATCH_RELATED:
                scored.append((score, t["id"]))
        for _, topic_id in sorted(scored, reverse=True)[:MAX_MENTIONS]:
            add(me, f"t:{topic_id}", "mentions")
        for source_id in built.get(n["id"], {}).get("sources", []):
            if source_id in sources:
                nodes.setdefault(f"s:{source_id}", _source_dot(source_id, sources[source_id]))
                add(me, f"s:{source_id}", "cites")
    for t in topics:
        for source_id in t["sources"]:
            if source_id in sources:
                nodes.setdefault(f"s:{source_id}", _source_dot(source_id, sources[source_id]))
                add(f"t:{t['id']}", f"s:{source_id}", "cites")
    for later in notes:
        for item in built.get(later["id"], {}).get("builds_on", []):
            earlier = note_by_name.get(_name(item))
            if earlier is not None:
                add(f"n:{later['id']}", f"n:{earlier['id']}", "builds_on")
    edges = _unique(edges)
    if focus:
        if focus not in nodes:
            raise DomainError("not_found", "That dot isn't in this workspace's graph.")
        near = (
            {focus}
            | {e["target"] for e in edges if e["source"] == focus}
            | {e["source"] for e in edges if e["target"] == focus}
        )
        nodes = {k: v for k, v in nodes.items() if k in near}
        edges = [e for e in edges if e["source"] in near and e["target"] in near]
    linked = {e["source"] for e in edges} | {e["target"] for e in edges}
    for dot in nodes.values():
        dot["links"] = sum(1 for e in edges if dot["id"] in (e["source"], e["target"]))
    return {
        "workspace_id": workspace_id,
        "focus": focus,
        "nodes": list(nodes.values()),
        "edges": edges,
        "counts": {
            "topics": sum(1 for d in nodes.values() if d["kind"] == "topic"),
            "notes": sum(1 for d in nodes.values() if d["kind"] == "note"),
            "sources": sum(1 for d in nodes.values() if d["kind"] == "source"),
            "missing": sum(1 for d in nodes.values() if d["kind"] == "missing"),
            "unlinked": sum(1 for k in nodes if k not in linked),
        },
    }


def note_links(db: Database, library, ctx: OwnerContext, note_id: str) -> dict:
    """What one note links to: its [[links]] resolved (for the reader to make them open), the
    topics it is about or mentions, and its small graph."""
    with db.read() as conn:
        row = conn.execute(
            "SELECT workspace_id FROM library_nodes WHERE id = ? AND owner_id = ?",
            (note_id, ctx.owner_id),
        ).fetchone()
        if row is None or not note_is_live(conn, note_id):
            raise DomainError("not_found", "That note isn't available.")
    found = graph(db, library, ctx, row["workspace_id"], focus=f"n:{note_id}")
    dots = {d["id"]: d for d in found["nodes"]}
    me = f"n:{note_id}"
    links, topics = [], []
    for e in found["edges"]:
        if e["source"] != me:
            continue
        target = dots[e["target"]]
        if e["kind"] == "link":
            links.append({"text": e.get("label", target["label"]), "target": target})
        elif e["kind"] in ("about", "mentions"):
            topics.append({**target, "why": e["kind"]})
    return {"note_id": note_id, "links": links, "topics": topics, "graph": found}


def _topics(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str,
            map_id: str | None) -> tuple[list[dict], list[dict]]:  # fmt: skip
    sql = (
        "SELECT n.id, n.map_id, n.title, n.why, n.status, n.depth, n.parent_id, n.match_json,"
        " m.title AS map_title FROM map_nodes n JOIN learning_maps m ON m.id = n.map_id"
        " WHERE m.owner_id = ? AND m.workspace_id = ? AND m.state = 'active'"
    )
    args: list = [ctx.owner_id, workspace_id]
    if map_id:
        sql += " AND m.id = ?"
        args.append(map_id)
    rows = conn.execute(sql + " ORDER BY m.created_at, n.position", args).fetchall()
    ids = {r["id"] for r in rows}
    resources: dict[str, list[str]] = {}
    for r in conn.execute(
        "SELECT r.node_id, r.source_id FROM map_resources r JOIN map_nodes n ON n.id = r.node_id"
        " WHERE n.owner_id = ? AND r.kind = 'location' AND r.source_id IS NOT NULL",
        (ctx.owner_id,),
    ):
        if r["node_id"] in ids:
            resources.setdefault(r["node_id"], []).append(r["source_id"])
    topics = [
        {
            "id": r["id"], "map_id": r["map_id"], "map_title": r["map_title"], "title": r["title"],
            "why": r["why"], "status": r["status"], "depth": r["depth"],
            "parent_id": r["parent_id"], "match": json.loads(r["match_json"]),
            "sources": list(dict.fromkeys(resources.get(r["id"], []))),
        }
        for r in rows
    ]  # fmt: skip
    edges: list[dict] = []
    for t in topics:
        if t["parent_id"] in ids:
            edges.append({"source": f"t:{t['parent_id']}", "target": f"t:{t['id']}",
                          "kind": "parent"})  # fmt: skip
    for e in conn.execute(
        "SELECT e.node_id, e.needs_id FROM map_edges e JOIN learning_maps m ON m.id = e.map_id"
        " WHERE m.owner_id = ? AND m.workspace_id = ? AND m.state = 'active'",
        (ctx.owner_id, workspace_id),
    ):
        if e["node_id"] in ids and e["needs_id"] in ids:
            edges.append({"source": f"t:{e['node_id']}", "target": f"t:{e['needs_id']}",
                          "kind": "needs"})  # fmt: skip
    for r in conn.execute(
        "SELECT r.a_id, r.b_id FROM map_related r JOIN learning_maps m ON m.id = r.map_id"
        " WHERE m.owner_id = ? AND m.workspace_id = ? AND m.state = 'active'",
        (ctx.owner_id, workspace_id),
    ):
        if r["a_id"] in ids and r["b_id"] in ids:
            edges.append({"source": f"t:{r['a_id']}", "target": f"t:{r['b_id']}",
                          "kind": "related"})  # fmt: skip
    return topics, edges


def _builds(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> dict[str, dict]:
    """Each made note's latest build: the sources its points came from, what it builds on."""
    out: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT b.note_id, b.spec_json, b.points_json FROM note_builds b"
        " WHERE b.owner_id = ? AND b.workspace_id = ? AND b.created_at = ("
        "   SELECT MAX(created_at) FROM note_builds WHERE note_id = b.note_id)",
        (ctx.owner_id, workspace_id),
    ):
        points = json.loads(r["points_json"])  # {point id: point} the note cites
        points = list(points.values()) if isinstance(points, dict) else points
        spec = json.loads(r["spec_json"])
        out[r["note_id"]] = {
            "sources": list(dict.fromkeys(p["source_id"] for p in points if p.get("source_id"))),
            "builds_on": spec.get("builds_on", []),
        }
    return out


def _topic_dot(t: dict) -> dict:
    return {
        "id": f"t:{t['id']}", "kind": "topic", "label": t["title"], "node_id": t["id"],
        "map_id": t["map_id"], "map_title": t["map_title"], "status": t["status"],
        "depth": t["depth"],
    }  # fmt: skip


def _source_dot(source_id: str, name: str) -> dict:
    return {"id": f"s:{source_id}", "kind": "source", "label": name, "source_id": source_id}


def _unique(edges: list[dict]) -> list[dict]:
    seen, out = set(), []
    for e in edges:
        key = (e["source"], e["target"], e["kind"])
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out
