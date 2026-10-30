"""Learning maps (whole-app plan R3): the spine every study mode hangs off.

A map is one subject in one workspace: its topics (nodes) in teaching order, what each topic
needs first, and resources to study it from. It comes from a hand-checked seed (seeds.py) or
is built from his own sources (builder.py), and it is only a proposal until he accepts it.

Records link to nodes by the words in them (each node's `match` list) or by his own choice:
recall items, DSA problems, interview questions, labs and misconceptions; the checks he
answers in Learn mode (learn.py) count for the topic they were on. Those links are the
evidence about a node, read back by fixed rules, never a made-up mastery percentage:

    not started  nothing linked has been practised
    shaky        an open misconception, or recent mistakes at least as many as successes
    fading       linked recall items have fallen below a 70% chance of being remembered
    solid        3+ pieces of practice on 2+ days, no mistakes in 21 days, recall holding
    practising   anything else

His own status (new, learning, solid, skip) always wins; when the evidence disagrees, the node
carries a suggestion he can take or ignore. "Next" is the first topic, in teaching order,
that isn't solid or skipped and whose prerequisites are.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.continuity.scope import clean_text, not_found, owner_today, require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.learning import fsrs
from assistant.maps.seeds import (
    ancestors,
    check_graph,
    seed,
    topological,
    tree_order,
)

STATUSES = ("new", "learning", "solid", "skip")
TARGETS = ("recall_item", "dsa_problem", "interview_question", "lab", "misconception")
RECENT_DAYS = 21
SHAKY_CHANCE = 0.7
SOLID_CHANCE = 0.85
SOLID_PRACTICE = 3
MAX_RESOURCES = 8
MAX_RELATED = 4  # per topic, from the words topics share
MATCH_RELATED = 5  # characters a shared phrase needs before it relates two topics
STATE_WORDS = {
    "not_started": "not started",
    "shaky": "shaky",
    "fading": "fading",
    "solid": "solid",
    "practising": "practising",
}


def _norm(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9+#]+", (text or "").lower())) + " "


def match_score(keywords: list[str], text: str) -> int:
    """How strongly a text names a topic: the length of the longest keyword in it, 0 if none."""
    hay = _norm(text)
    best = 0
    for word in keywords:
        needle = _norm(word)
        if needle.strip() and needle in hay:
            best = max(best, len(needle.strip()))
    return best


class MapService:
    def __init__(self, db: Database, clock: Clock, retrieval=None) -> None:
        self.db = db
        self.clock = clock
        self.retrieval = retrieval

    # Making maps

    def adopt_seed(
        self, ctx: OwnerContext, workspace_id: str, seed_id: str, request_id: str
    ) -> dict:
        """A seed becomes a proposed map in the workspace (or the one it already made)."""
        found = seed(seed_id)

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            existing = conn.execute(
                "SELECT id FROM learning_maps WHERE owner_id = ? AND workspace_id = ?"
                " AND seed_id = ? AND state IN ('proposed', 'active')",
                (ctx.owner_id, workspace_id, seed_id),
            ).fetchone()
            if existing is not None:
                return {"id": existing["id"]}
            map_id = insert_map(
                conn, ctx, self.clock, workspace_id, found["title"], found["summary"],
                found["nodes"], origin="seed", seed_id=seed_id,
            )  # fmt: skip
            return {"id": map_id}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "map.seed",
                {"workspace_id": workspace_id, "seed": seed_id}, mutation, self.clock,
            )  # fmt: skip
        return self.get(ctx, made["id"])

    def accept(self, ctx: OwnerContext, map_id: str, request_id: str) -> dict:
        return self._decide(ctx, map_id, "active", request_id)

    def dismiss(self, ctx: OwnerContext, map_id: str, request_id: str) -> dict:
        return self._decide(ctx, map_id, "dismissed", request_id)

    def _decide(self, ctx: OwnerContext, map_id: str, target: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = _map_row(conn, ctx, map_id)
            if row["state"] == target:
                return {}
            if target == "active" and row["state"] != "proposed":
                raise DomainError("conflict", "Only a proposed map can be accepted.")
            conn.execute(
                "UPDATE learning_maps SET state = ?, updated_at = ? WHERE id = ?",
                (target, stamp(self.clock.now()), map_id),
            )
            if target == "active":
                relink(conn, ctx, self.clock, map_id)
            return {}

        with self.db.write() as conn:
            apply_once(conn, ctx, request_id, f"map.{target}", {"id": map_id}, mutation, self.clock)
        return self.get(ctx, map_id)

    # His own marks and links

    def set_status(self, ctx: OwnerContext, node_id: str, status: str, request_id: str) -> dict:
        if status not in STATUSES:
            raise DomainError("invalid", f"Status must be one of {', '.join(STATUSES)}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            node = _node_row(conn, ctx, node_id)
            conn.execute(
                "UPDATE map_nodes SET status = ?, status_at = ? WHERE id = ?",
                (status, stamp(self.clock.now()), node_id),
            )
            return {"map_id": node["map_id"]}

        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, "map.node.status",
                {"id": node_id, "status": status}, mutation, self.clock,
            )  # fmt: skip
        return self.node(ctx, node_id) | {"map_id": done["map_id"]}

    def link(
        self, ctx: OwnerContext, node_id: str, target_kind: str, target_id: str, request_id: str
    ) -> dict:
        if target_kind not in TARGETS:
            raise DomainError("invalid", f"Only {', '.join(TARGETS)} can be linked to a topic.")
        target_id = clean_text(target_id, "The record", 200)

        def mutation(conn: sqlite3.Connection) -> dict:
            node = _node_row(conn, ctx, node_id)
            # One topic per record within a map: his link replaces a matched one.
            conn.execute(
                "DELETE FROM map_links WHERE owner_id = ? AND target_kind = ? AND target_id = ?"
                " AND node_id IN (SELECT id FROM map_nodes WHERE map_id = ?)",
                (ctx.owner_id, target_kind, target_id, node["map_id"]),
            )
            conn.execute(
                "INSERT INTO map_links (owner_id, node_id, target_kind, target_id, linked_by,"
                " created_at) VALUES (?, ?, ?, ?, 'owner', ?)",
                (ctx.owner_id, node_id, target_kind, target_id, stamp(self.clock.now())),
            )
            return {}

        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "map.link",
                {"node": node_id, "kind": target_kind, "id": target_id}, mutation, self.clock,
            )  # fmt: skip
        return self.node(ctx, node_id)

    # Reading

    def list(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM learning_maps WHERE owner_id = ? AND workspace_id = ?"
                " AND state != 'dismissed' ORDER BY state = 'proposed', created_at",
                (ctx.owner_id, workspace_id),
            ).fetchall()
        return [self.get(ctx, row["id"], brief=True) for row in rows]

    def active(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        return [m for m in self.list(ctx, workspace_id) if m["state"] == "active"]

    def get(self, ctx: OwnerContext, map_id: str, *, brief: bool = False) -> dict:
        with self.db.write() as conn:
            row = _map_row(conn, ctx, map_id)
            if row["state"] == "active":
                relink(conn, ctx, self.clock, map_id)
            nodes = read_nodes(conn, ctx, self.clock, map_id)
        counts = {s: 0 for s in STATUSES}
        for n in nodes:
            counts[n["status"]] += 1
        by_id = {n["id"]: n for n in nodes}
        leaves = [n for n in nodes if not n["children"]]
        out = {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "title": row["title"],
            "summary": row["summary"],
            "origin": row["origin"],
            "seed_id": row["seed_id"],
            "made_from": row["made_from"],
            "instruction": row["instruction"],
            "state": row["state"],
            "counts": counts,
            "topics": len(nodes),
            "levels": 1 + max((n["depth"] for n in nodes), default=0),
            "progress": {"done": sum(1 for n in leaves if done(n, by_id)), "total": len(leaves)},
            "next": next_up(nodes),
        }
        if not brief:
            out["nodes"] = nodes
        return out

    def node(self, ctx: OwnerContext, node_id: str) -> dict:
        """One topic in full: what it needs, its resources, what is linked, and the learner
        summary a tutor reads before teaching it."""
        with self.db.read() as conn:
            row = _node_row(conn, ctx, node_id)
            nodes = read_nodes(conn, ctx, self.clock, row["map_id"])
            workspace_id = conn.execute(
                "SELECT workspace_id FROM learning_maps WHERE id = ?", (row["map_id"],)
            ).fetchone()["workspace_id"]
            linked = _linked(conn, ctx, node_id)
            notes = node_notes(conn, ctx, node_id)
            breakdown = latest_breakdown(conn, ctx, node_id)
            making = conn.execute(
                "SELECT id, state FROM jobs WHERE owner_id = ? AND kind = 'make_notes'"
                " AND state IN ('queued', 'running')"
                " AND json_extract(payload_json, '$.map_node_id') = ? ORDER BY created_at",
                (ctx.owner_id, node_id),
            ).fetchall()
        node = next(n for n in nodes if n["id"] == node_id)
        by_id = {n["id"]: n for n in nodes}
        resources = list(node["resources"])
        if self.retrieval is not None and len(resources) < MAX_RESOURCES:
            seen = {(r.get("source_id"), r.get("location_id")) for r in resources}
            try:
                hits = self.retrieval.search(ctx, workspace_id, node["title"], limit=4)
            except DomainError:
                hits = []
            for hit in hits:
                if (hit.source_id, hit.location_id) in seen:
                    continue
                resources.append(
                    {
                        "kind": "location",
                        "source_id": hit.source_id,
                        "location_id": hit.location_id,
                        "title": hit.title,
                        "label": hit.heading,
                        "found": "search",
                    }
                )
        return {
            **node,
            "map_id": row["map_id"],
            "workspace_id": workspace_id,
            "resources": resources[:MAX_RESOURCES],
            "linked": linked,
            "path": [{"id": a, "title": by_id[a]["title"]} for a in _ancestor_ids(node, by_id)],
            "notes": notes,
            "notes_jobs": [{"job_id": j["id"], "state": j["state"]} for j in making],
            "breakdown": breakdown,
            "learner_summary": learner_summary(node, nodes),
        }

    def node_for(self, conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str | None,
                 text: str) -> dict | None:  # fmt: skip
        """The active-map topic a text is most clearly about, or None."""
        sql = (
            "SELECT n.id, n.title, n.match_json, n.map_id FROM map_nodes n"
            " JOIN learning_maps m ON m.id = n.map_id WHERE m.owner_id = ? AND m.state = 'active'"
        )
        args: list = [ctx.owner_id]
        if workspace_id is not None:
            sql += " AND m.workspace_id = ?"
            args.append(workspace_id)
        best, score = None, 0
        for n in conn.execute(sql, args):
            s = match_score(json.loads(n["match_json"]) + [n["title"]], text)
            if s > score:
                best, score = {"id": n["id"], "title": n["title"], "map_id": n["map_id"]}, s
        return best


# Storing


def insert_map(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    workspace_id: str,
    title: str,
    summary: str,
    nodes: list[dict],
    *,
    origin: str,
    seed_id: str | None = None,
    job_id: str | None = None,
    made_from: str = "sources",
    instruction: str = "",
) -> str:
    """Store a proposed map from nodes {key, title, why, needs, parent?, related?, match?,
    labs?, general?, resources?}; the order given is the teaching order, fixed so that
    prerequisites and the topic above come first."""
    problems = check_graph(nodes)
    if problems:
        raise DomainError("invalid", "; ".join(problems))
    now = stamp(clock.now())
    map_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO learning_maps (id, owner_id, workspace_id, title, summary, origin, seed_id,"
        " job_id, state, made_from, instruction, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?, ?, ?)",
        (map_id, ctx.owner_id, workspace_id, title[:200], summary[:1000], origin, seed_id, job_id,
         made_from, instruction[:500], now, now),
    )  # fmt: skip
    add_nodes(conn, ctx, map_id, nodes)
    return map_id


def add_nodes(
    conn: sqlite3.Connection, ctx: OwnerContext, map_id: str, nodes: list[dict],
    under: str | None = None,
) -> dict[str, str]:  # fmt: skip
    """Insert topics into a map (under one existing topic, for a breakdown). `needs` and
    `related` may name the new topics' keys or keys already in the map. Positions are then
    worked out again for the whole map. Returns {key: node id} for the new topics."""
    existing = {
        r["key"]: (r["id"], r["depth"])
        for r in conn.execute("SELECT id, key, depth FROM map_nodes WHERE map_id = ?", (map_id,))
    }
    base = existing[next(k for k, v in existing.items() if v[0] == under)][1] + 1 if under else 0
    new_keys = {n["key"] for n in nodes}
    parent = {n["key"]: (n.get("parent") or None) for n in nodes}
    ids: dict[str, str] = {}
    for n in nodes:
        ids[n["key"]] = uuid.uuid4().hex
    for key in tree_order(nodes):
        n = next(x for x in nodes if x["key"] == key)
        up = parent[key]
        parent_id = ids[up] if up in new_keys else under
        depth = base + len([a for a in ancestors(key, parent) if a in new_keys])
        conn.execute(
            "INSERT INTO map_nodes (id, owner_id, map_id, key, title, why, position, match_json,"
            " labs_json, general, parent_id, depth) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)",
            (ids[key], ctx.owner_id, map_id, key, n["title"][:200], n.get("why", "")[:500],
             json.dumps(n.get("match", [])), json.dumps(n.get("labs", [])),
             int(bool(n.get("general"))), parent_id, depth),
        )  # fmt: skip
        for i, r in enumerate(n.get("resources", [])[:MAX_RESOURCES]):
            conn.execute(
                "INSERT INTO map_resources (node_id, position, kind, source_id, location_id, url,"
                " label, title) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ids[key], i, r["kind"], r.get("source_id"), r.get("location_id"), r.get("url"),
                 r.get("label", "")[:80], r.get("title", "")[:200]),
            )  # fmt: skip
    known = {**{k: v[0] for k, v in existing.items()}, **ids}
    for n in nodes:
        for need in n.get("needs", []):
            if need in known and known[need] != ids[n["key"]]:
                conn.execute(
                    "INSERT OR IGNORE INTO map_edges (map_id, node_id, needs_id) VALUES (?, ?, ?)",
                    (map_id, ids[n["key"]], known[need]),
                )
        for other in n.get("related", [])[:MAX_RELATED]:
            if other in known:
                relate(conn, map_id, ids[n["key"]], known[other], "model")
    reorder(conn, map_id)
    relate_by_words(conn, map_id)
    return ids


def map_shape(conn: sqlite3.Connection, map_id: str) -> list[dict]:
    """The map's topics as check_graph and topological take them: key, parent, needs."""
    rows = conn.execute(
        "SELECT id, key, parent_id FROM map_nodes WHERE map_id = ? ORDER BY position, rowid",
        (map_id,),
    ).fetchall()
    key_of = {r["id"]: r["key"] for r in rows}
    needs: dict[str, list[str]] = {}
    for e in conn.execute("SELECT node_id, needs_id FROM map_edges WHERE map_id = ?", (map_id,)):
        needs.setdefault(e["node_id"], []).append(key_of[e["needs_id"]])
    return [
        {"id": r["id"], "key": r["key"], "parent": key_of.get(r["parent_id"]),
         "needs": needs.get(r["id"], [])}
        for r in rows
    ]  # fmt: skip


def reorder(conn: sqlite3.Connection, map_id: str) -> None:
    """Number the topics in teaching order: what a topic needs, and the topic it sits under,
    come before it."""
    shape = map_shape(conn, map_id)
    order = topological(shape) or [n["key"] for n in shape]
    by_key = {n["key"]: n["id"] for n in shape}
    for position, key in enumerate(order):
        conn.execute("UPDATE map_nodes SET position = ? WHERE id = ?", (position, by_key[key]))


def relate(conn: sqlite3.Connection, map_id: str, a: str, b: str, by: str) -> None:
    if a == b:
        return
    low, high = sorted((a, b))
    conn.execute(
        "INSERT OR IGNORE INTO map_related (map_id, a_id, b_id, linked_by) VALUES (?, ?, ?, ?)",
        (map_id, low, high, by),
    )


def relate_by_words(conn: sqlite3.Connection, map_id: str) -> None:
    """Relate topics in different places in the map when one's description names the other
    (its title or one of its words). A topic's own parent, children and prerequisites are
    already linked, so they are left out; each topic gets at most MAX_RELATED this way."""
    rows = conn.execute(
        "SELECT id, title, why, match_json, parent_id FROM map_nodes WHERE map_id = ?", (map_id,)
    ).fetchall()
    if len(rows) < 2:
        return
    parent = {r["id"]: r["parent_id"] for r in rows}
    edges = {
        frozenset((e["node_id"], e["needs_id"]))
        for e in conn.execute("SELECT node_id, needs_id FROM map_edges WHERE map_id = ?", (map_id,))
    }
    count: dict[str, int] = {}
    for r in conn.execute("SELECT a_id, b_id FROM map_related WHERE map_id = ?", (map_id,)):
        count[r["a_id"]] = count.get(r["a_id"], 0) + 1
        count[r["b_id"]] = count.get(r["b_id"], 0) + 1
    names = {
        r["id"]: [w for w in json.loads(r["match_json"]) + [r["title"]]
                  if len(w.strip()) >= MATCH_RELATED]
        for r in rows
    }  # fmt: skip
    for a in rows:
        text = f"{a['title']} {a['why']}"
        for b in rows:
            if a["id"] == b["id"] or parent[a["id"]] == b["id"] or parent[b["id"]] == a["id"]:
                continue
            if frozenset((a["id"], b["id"])) in edges:
                continue
            if count.get(a["id"], 0) >= MAX_RELATED or count.get(b["id"], 0) >= MAX_RELATED:
                continue
            if match_score(names[b["id"]], text) >= MATCH_RELATED:
                before = conn.total_changes
                relate(conn, map_id, a["id"], b["id"], "match")
                if conn.total_changes > before:
                    count[a["id"]] = count.get(a["id"], 0) + 1
                    count[b["id"]] = count.get(b["id"], 0) + 1


def relink(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock, map_id: str) -> None:
    """Link records to the map's topics by the words in them. His own links are kept; each
    record goes to at most one topic per map, the one it names most clearly."""
    nodes = conn.execute(
        "SELECT id, title, match_json, labs_json FROM map_nodes WHERE map_id = ?", (map_id,)
    ).fetchall()
    if not nodes:
        return
    workspace_id = conn.execute(
        "SELECT workspace_id FROM learning_maps WHERE id = ?", (map_id,)
    ).fetchone()["workspace_id"]
    owned = {
        (r["target_kind"], r["target_id"])
        for r in conn.execute(
            "SELECT l.target_kind, l.target_id FROM map_links l"
            " JOIN map_nodes n ON n.id = l.node_id WHERE n.map_id = ? AND l.linked_by = 'owner'",
            (map_id,),
        )
    }
    conn.execute(
        "DELETE FROM map_links WHERE linked_by = 'match' AND node_id IN"
        " (SELECT id FROM map_nodes WHERE map_id = ?)",
        (map_id,),
    )
    keywords = {n["id"]: json.loads(n["match_json"]) + [n["title"]] for n in nodes}
    now = stamp(clock.now())

    def best(text: str) -> str | None:
        top, score = None, 0
        for node_id, words in keywords.items():
            s = match_score(words, text)
            if s > score:
                top, score = node_id, s
        return top

    def add(node_id: str | None, kind: str, target_id: str) -> None:
        if node_id is None or (kind, target_id) in owned:
            return
        conn.execute(
            "INSERT OR IGNORE INTO map_links (owner_id, node_id, target_kind, target_id,"
            " linked_by, created_at) VALUES (?, ?, ?, ?, 'match', ?)",
            (ctx.owner_id, node_id, kind, target_id, now),
        )

    for n in nodes:
        for lab in json.loads(n["labs_json"]):
            add(n["id"], "lab", lab)
    for r in conn.execute(
        "SELECT id, question FROM recall_items WHERE owner_id = ? AND workspace_id = ?"
        " AND state = 'active'",
        (ctx.owner_id, workspace_id),
    ):
        add(best(r["question"]), "recall_item", r["id"])
    for r in conn.execute(
        "SELECT p.id, p.title, p.tags_json, (SELECT b.brief_json FROM dsa_briefs b"
        " WHERE b.problem_id = p.id ORDER BY b.created_at DESC LIMIT 1) AS brief"
        " FROM dsa_problems p WHERE p.owner_id = ?",
        (ctx.owner_id,),
    ):
        tags = " ".join(json.loads(r["tags_json"]))
        pattern = ""
        if r["brief"]:
            try:
                pattern = json.loads(r["brief"]).get("pattern", "")
            except (ValueError, AttributeError):
                pattern = ""
        add(best(f"{pattern} {tags}") or best(r["title"]), "dsa_problem", r["id"])
    for r in conn.execute(
        "SELECT q.id, q.topic, v.text FROM interview_questions q"
        " JOIN interview_question_versions v ON v.question_id = q.id"
        " AND v.version = q.current_version WHERE q.owner_id = ?",
        (ctx.owner_id,),
    ):
        add(best(f"{r['topic']} {r['text']}"), "interview_question", r["id"])
    for r in conn.execute(
        "SELECT id, statement, topic FROM misconceptions WHERE owner_id = ? AND workspace_id = ?"
        " AND state IN ('open', 'repairing')",
        (ctx.owner_id, workspace_id),
    ):
        add(best(f"{r['topic']} {r['statement']}"), "misconception", r["id"])


# Evidence


def read_nodes(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock, map_id: str) -> list:
    """The map's topics the way it reads: each topic, then the topics under it, siblings in
    teaching order. A topic with topics under it carries their progress."""
    today = owner_today(conn, ctx, clock)
    zone = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()[0]
    rows = conn.execute(
        "SELECT * FROM map_nodes WHERE map_id = ? ORDER BY position", (map_id,)
    ).fetchall()
    needs: dict[str, list[str]] = {}
    for e in conn.execute("SELECT node_id, needs_id FROM map_edges WHERE map_id = ?", (map_id,)):
        needs.setdefault(e["node_id"], []).append(e["needs_id"])
    related: dict[str, list[tuple[str, str]]] = {}
    for r in conn.execute(
        "SELECT a_id, b_id, linked_by FROM map_related WHERE map_id = ?", (map_id,)
    ):
        related.setdefault(r["a_id"], []).append((r["b_id"], r["linked_by"]))
        related.setdefault(r["b_id"], []).append((r["a_id"], r["linked_by"]))
    titles = {r["id"]: r["title"] for r in rows}
    children: dict[str, list[str]] = {}
    for r in rows:
        if r["parent_id"]:
            children.setdefault(r["parent_id"], []).append(r["id"])
    nodes = []
    for r in rows:
        evidence = node_evidence(conn, ctx, r["id"], today, zone)
        resources = [
            {k: res[k] for k in ("kind", "source_id", "location_id", "url", "label", "title")}
            for res in conn.execute(
                "SELECT * FROM map_resources WHERE node_id = ? ORDER BY position", (r["id"],)
            )
        ]
        nodes.append(
            {
                "id": r["id"],
                "key": r["key"],
                "title": r["title"],
                "why": r["why"],
                "position": r["position"],
                "parent_id": r["parent_id"],
                "depth": r["depth"],
                "children": children.get(r["id"], []),
                "status": r["status"],
                "general": bool(r["general"]),
                "needs": needs.get(r["id"], []),
                "related": [
                    {"id": other, "title": titles[other], "by": by}
                    for other, by in related.get(r["id"], [])
                    if other in titles
                ],
                "labs": json.loads(r["labs_json"]),
                "resources": resources,
                "evidence": evidence,
                "suggestion": suggestion(r["status"], evidence["state"]),
            }
        )
    by_key = {n["key"]: n for n in nodes}
    key_of = {n["id"]: n["key"] for n in nodes}
    shape = [{"key": n["key"], "parent": key_of.get(n["parent_id"])} for n in nodes]
    ordered = [by_key[k] for k in tree_order(shape)]
    by_id = {n["id"]: n for n in ordered}
    for n in ordered:
        if n["children"]:
            n["children"] = [c["id"] for c in ordered if c["parent_id"] == n["id"]]
            below = leaves_under(n, by_id)
            n["progress"] = {"done": sum(1 for x in below if done(x, by_id)), "total": len(below)}
    return ordered


def leaves_under(node: dict, by_id: dict[str, dict]) -> list[dict]:
    """The topics with nothing under them, below this one (the topic itself when it has none)."""
    if not node["children"]:
        return [node]
    out: list[dict] = []
    for child in node["children"]:
        if child in by_id:
            out += leaves_under(by_id[child], by_id)
    return out


def node_evidence(
    conn: sqlite3.Connection, ctx: OwnerContext, node_id: str, today: date, zone: str
) -> dict:
    """What the linked records say about a topic, by fixed rules."""
    tz = ZoneInfo(zone)
    since = today - timedelta(days=RECENT_DAYS)

    def day(at: str) -> date:
        return datetime.fromisoformat(at).astimezone(tz).date()

    events: list[tuple[date, str, str]] = []  # (day, "mistake" or "strength", label)
    chances: list[float] = []
    open_misconceptions = 0
    links = conn.execute(
        "SELECT target_kind, target_id FROM map_links WHERE node_id = ?", (node_id,)
    ).fetchall()
    for link in links:
        kind, tid = link["target_kind"], link["target_id"]
        if kind == "recall_item":
            item = conn.execute(
                "SELECT question FROM recall_items WHERE id = ? AND owner_id = ?",
                (tid, ctx.owner_id),
            ).fetchone()
            if item is None:
                continue
            history = []
            for rv in conn.execute(
                "SELECT reviewed_on, result, passed, hints, confidence FROM recall_reviews"
                " WHERE item_id = ? ORDER BY id",
                (tid,),
            ):
                result = rv["result"] or ("right" if rv["passed"] else "wrong")
                on = date.fromisoformat(rv["reviewed_on"])
                g = fsrs.grade(result, rv["hints"] or 0, rv["confidence"] or "ok")
                history.append((on, g))
                events.append(
                    (
                        on,
                        "mistake"
                        if result == "wrong"
                        else "strength"
                        if result == "right" and not rv["hints"]
                        else "assisted",
                        item["question"][:120],
                    )
                )
            memory = fsrs.replay(history)
            if memory is not None:
                chances.append(memory.retrievability(today))
        elif kind == "dsa_problem":
            from assistant.dsa.sessions import _events, help_used

            problem = conn.execute(
                "SELECT title FROM dsa_problems WHERE id = ? AND owner_id = ?", (tid, ctx.owner_id)
            ).fetchone()
            if problem is None:
                continue
            for s in conn.execute(
                "SELECT id, ended_at FROM dsa_sessions WHERE problem_id = ? AND owner_id = ?"
                " AND state = 'ended' AND ended_at IS NOT NULL",
                (tid, ctx.owner_id),
            ):
                needed = help_used(_events(conn, s["id"]))["needed_help"]
                events.append(
                    (day(s["ended_at"]), "mistake" if needed else "strength", problem["title"])
                )
        elif kind == "interview_question":
            for rv in conn.execute(
                "SELECT r.created_at, v.text, (SELECT MIN(sc.score) FROM interview_scores sc"
                " WHERE sc.review_id = r.id AND NOT EXISTS (SELECT 1 FROM disputes d"
                " WHERE d.owner_id = sc.owner_id AND d.target_kind = 'interview_score'"
                " AND d.target_id = sc.id)) AS lowest FROM interview_reviews r"
                " LEFT JOIN interview_questions q ON q.id = r.question_id"
                " LEFT JOIN interview_question_versions v ON v.question_id = q.id"
                " AND v.version = q.current_version"
                " WHERE r.question_id = ? AND r.owner_id = ?",
                (tid, ctx.owner_id),
            ):
                if rv["lowest"] is None:
                    continue
                events.append(
                    (day(rv["created_at"]), "mistake" if rv["lowest"] <= 2 else "strength",
                     (rv["text"] or "")[:120])
                )  # fmt: skip
        elif kind == "lab":
            for run in conn.execute(
                "SELECT created_at, prediction_json FROM lab_runs WHERE owner_id = ? AND lab_id = ?"
                " AND prediction_json IS NOT NULL",
                (ctx.owner_id, tid),
            ):
                verdict = json.loads(run["prediction_json"]).get("verdict")
                if verdict in ("right", "off"):
                    events.append(
                        (day(run["created_at"]), "strength" if verdict == "right" else "mistake",
                         f"{tid} lab prediction")
                    )  # fmt: skip
        elif kind == "misconception":
            row = conn.execute(
                "SELECT state FROM misconceptions WHERE id = ? AND owner_id = ?",
                (tid, ctx.owner_id),
            ).fetchone()
            if row is not None and row["state"] in ("open", "repairing"):
                open_misconceptions += 1
    for check in conn.execute(
        "SELECT created_at, outcome, question FROM learn_checks WHERE node_id = ? AND owner_id = ?"
        " AND attempt_id IS NULL",
        (node_id, ctx.owner_id),
    ):
        # Legacy checks retain no answer or assistance history; a model's "right" alone
        # cannot establish independent strength. They remain useful practice history.
        kind = "mistake" if check["outcome"] == "wrong" else "unverified"
        events.append((day(check["created_at"]), kind, check["question"][:120]))
    for attempt in conn.execute(
        "SELECT c.submitted_at, c.outcome, c.assistance, a.prompt FROM attempt_contexts c"
        " JOIN attempts a ON a.id = c.attempt_id JOIN attempt_feedback f ON f.id = c.feedback_id"
        " WHERE c.topic_id = ? AND c.owner_id = ? AND f.origin IN ('model', 'rule')"
        " AND NOT EXISTS (SELECT 1 FROM disputes d WHERE d.owner_id = c.owner_id"
        " AND d.target_kind = 'attempt_feedback' AND d.target_id = c.feedback_id)",
        (node_id, ctx.owner_id),
    ):
        kind = (
            "mistake"
            if attempt["outcome"] == "wrong"
            else "strength"
            if (attempt["outcome"] == "right" and attempt["assistance"] == "independent")
            else "assisted"
        )
        events.append((day(attempt["submitted_at"]), kind, attempt["prompt"][:120]))
    recent = [e for e in events if e[0] >= since]
    mistakes = [e for e in recent if e[1] == "mistake"]
    strengths = [e for e in recent if e[1] == "strength"]
    chance = round(min(chances), 2) if chances else None
    days = {e[0] for e in events}
    if not events and not open_misconceptions:
        state = "not_started"
    elif open_misconceptions or (mistakes and len(mistakes) >= len(strengths)):
        state = "shaky"
    elif chance is not None and chance < SHAKY_CHANCE:
        state = "fading"
    elif (
        sum(e[1] == "strength" for e in events) >= SOLID_PRACTICE
        and len(days) >= 2
        and not mistakes
        and (chance is None or chance >= SOLID_CHANCE)
    ):
        state = "solid"
    else:
        state = "practising"
    return {
        "state": state,
        "words": STATE_WORDS[state],
        "linked": len(links),
        "practice": len(events),
        "recent_mistakes": [e[2] for e in sorted(mistakes, reverse=True)[:3]],
        "open_misconceptions": open_misconceptions,
        "recall_chance": chance,
        "last_practised": max(days).isoformat() if days else None,
    }


def suggestion(status: str, state: str) -> str | None:
    """A change of status the evidence suggests, for him to take or ignore."""
    if status == "skip":
        return None
    if state == "solid" and status != "solid":
        return "solid"
    if state in ("shaky", "fading") and status == "solid":
        return "learning"
    if state in ("practising", "shaky", "fading") and status == "new":
        return "learning"
    return None


def done(node: dict, by_id: dict[str, dict] | None = None) -> bool:
    """Solid or skipped; a topic with topics under it is also done once all of them are, and
    a topic under a skipped or solid one counts as done with it."""
    if node["status"] in ("solid", "skip"):
        return True
    if by_id is None:
        return False
    up = node.get("parent_id")
    seen = set()
    while up and up in by_id and up not in seen:
        seen.add(up)
        if by_id[up]["status"] in ("solid", "skip"):
            return True
        up = by_id[up].get("parent_id")
    if node.get("children"):
        return all(_done_below(by_id[c], by_id) for c in node["children"] if c in by_id)
    return False


def _done_below(node: dict, by_id: dict[str, dict]) -> bool:
    if node["status"] in ("solid", "skip"):
        return True
    kids = [by_id[c] for c in node.get("children", []) if c in by_id]
    return bool(kids) and all(_done_below(k, by_id) for k in kids)


def path(node: dict, by_id: dict[str, dict]) -> list[str]:
    """The titles above a topic, from the top down."""
    out: list[str] = []
    up = node.get("parent_id")
    while up and up in by_id and by_id[up]["title"] not in out:
        out.insert(0, by_id[up]["title"])
        up = by_id[up].get("parent_id")
    return out


def next_up(nodes: list[dict]) -> dict | None:
    """What to work on next: a topic he is learning first (the deepest one), then the first
    topic in reading order with nothing under it that isn't done, whose prerequisites and
    whose parents' prerequisites are done."""
    by_id = {n["id"]: n for n in nodes}
    learning = [n for n in nodes if n["status"] == "learning" and not done(n, by_id)]
    for n in learning:
        if not any(by_id[c]["status"] == "learning" for c in n.get("children", []) if c in by_id):
            return {"id": n["id"], "title": n["title"], "why": "You're learning this now."}
    for n in nodes:
        if n.get("children") or done(n, by_id):
            continue
        wanted = list(n["needs"])
        up = n.get("parent_id")
        while up and up in by_id:
            wanted += by_id[up]["needs"]
            up = by_id[up].get("parent_id")
        if all(done(by_id[x], by_id) for x in wanted if x in by_id):
            why = "Its prerequisites are done." if wanted else "It comes first in this map."
            return {"id": n["id"], "title": n["title"], "why": why}
    return None


def learner_summary(node: dict, nodes: list[dict]) -> str:
    """What a tutor should know before teaching this topic (Khanmigo's lesson: recent attempts
    and unmastered prerequisites help; raw logs don't)."""
    by_id = {n["id"]: n for n in nodes}
    ev = node["evidence"]
    lines = [f"Topic: {node['title']}. His status: {node['status']}; the evidence: {ev['words']}."]
    above = path(node, by_id)
    if above:
        lines.append("Part of: " + " > ".join(above) + ".")
    if node.get("children"):
        under = [by_id[c]["title"] for c in node["children"] if c in by_id]
        lines.append(
            "It has topics under it: " + ", ".join(under) + ". Give the overview that ties them"
            " together; teach each one on its own."
        )
    if ev["recall_chance"] is not None:
        lines.append(
            f"Recall on it: about {fsrs.percent(ev['recall_chance'])}% chance he remembers"
            " the weakest linked question today."
        )
    if ev["recent_mistakes"]:
        lines.append("Recent mistakes on: " + "; ".join(ev["recent_mistakes"]) + ".")
    if ev["open_misconceptions"]:
        lines.append(f"Open misconceptions linked: {ev['open_misconceptions']}.")
    weak = [
        by_id[x]["title"]
        for x in node["needs"]
        if x in by_id
        and (not done(by_id[x], by_id) or by_id[x]["evidence"]["state"] in ("shaky", "fading"))
    ]
    if weak:
        lines.append(
            "Prerequisites not yet solid: " + ", ".join(weak)
            + ". Check these briefly first, with a question each, before going on."
        )  # fmt: skip
    if node.get("related"):
        lines.append(
            "Related topics elsewhere in the map: "
            + ", ".join(r["title"] for r in node["related"])
            + ". Point out the connection where it helps."
        )  # fmt: skip
    return "\n".join(lines)


def _ancestor_ids(node: dict, by_id: dict[str, dict]) -> list[str]:
    out: list[str] = []
    up = node.get("parent_id")
    while up and up in by_id and up not in out:
        out.insert(0, up)
        up = by_id[up].get("parent_id")
    return out


def node_notes(conn: sqlite3.Connection, ctx: OwnerContext, node_id: str) -> list[dict]:
    """Notes made for this topic, still out of Trash."""
    from assistant.library.service import note_is_live

    rows = conn.execute(
        "SELECT n.id, n.title, n.kind, l.created_at FROM map_node_notes l"
        " JOIN library_nodes n ON n.id = l.note_id"
        " WHERE l.node_id = ? AND l.owner_id = ? AND n.trashed_at IS NULL ORDER BY l.created_at",
        (node_id, ctx.owner_id),
    ).fetchall()
    return [
        {"id": r["id"], "title": r["title"], "kind": r["kind"], "href": f"/library/notes/{r['id']}"}
        for r in rows
        if note_is_live(conn, r["id"])
    ]


def latest_breakdown(conn: sqlite3.Connection, ctx: OwnerContext, node_id: str) -> dict | None:
    """The topic's breakdown that still needs something: being made, waiting for his OK, or
    failed. None once he has accepted or dismissed it."""
    row = conn.execute(
        "SELECT * FROM map_breakdowns WHERE node_id = ? AND owner_id = ?"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (node_id, ctx.owner_id),
    ).fetchone()
    if row is None or row["state"] in ("accepted", "dismissed"):
        return None
    return breakdown_json(row)


def breakdown_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "node_id": row["node_id"],
        "map_id": row["map_id"],
        "state": row["state"],
        "instruction": row["instruction"],
        "children": [
            {
                "key": c["key"],
                "title": c["title"],
                "why": c["why"],
                "from_sources": bool(c.get("resources")),
            }
            for c in json.loads(row["children_json"])
        ],
        "problem": row["problem"],
        "job_id": row["job_id"],
        "created_at": row["created_at"],
    }


def _linked(conn: sqlite3.Connection, ctx: OwnerContext, node_id: str) -> list[dict]:
    out = []
    for link in conn.execute(
        "SELECT target_kind, target_id, linked_by FROM map_links WHERE node_id = ?"
        " ORDER BY target_kind, created_at",
        (node_id,),
    ):
        kind, tid = link["target_kind"], link["target_id"]
        label = tid
        if kind == "recall_item":
            row = conn.execute("SELECT question FROM recall_items WHERE id = ?", (tid,)).fetchone()
            label = row["question"] if row else ""
        elif kind == "dsa_problem":
            row = conn.execute(
                "SELECT number, title FROM dsa_problems WHERE id = ?", (tid,)
            ).fetchone()
            label = (f"{row['number']}. " if row and row["number"] else "") + (
                row["title"] if row else ""
            )
        elif kind == "interview_question":
            row = conn.execute(
                "SELECT v.text FROM interview_questions q JOIN interview_question_versions v"
                " ON v.question_id = q.id AND v.version = q.current_version WHERE q.id = ?",
                (tid,),
            ).fetchone()
            label = row["text"] if row else ""
        elif kind == "misconception":
            row = conn.execute(
                "SELECT statement FROM misconceptions WHERE id = ?", (tid,)
            ).fetchone()
            label = row["statement"] if row else ""
        if label:
            out.append({"kind": kind, "id": tid, "label": label[:200], "by": link["linked_by"]})
    return out


def _map_row(conn: sqlite3.Connection, ctx: OwnerContext, map_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM learning_maps WHERE id = ? AND owner_id = ?", (map_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("map")
    return row


def _node_row(conn: sqlite3.Connection, ctx: OwnerContext, node_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM map_nodes WHERE id = ? AND owner_id = ?", (node_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("topic")
    return row
