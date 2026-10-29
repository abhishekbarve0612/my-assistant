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
from assistant.maps.seeds import check_graph, seed, topological

STATUSES = ("new", "learning", "solid", "skip")
TARGETS = ("recall_item", "dsa_problem", "interview_question", "lab", "misconception")
RECENT_DAYS = 21
SHAKY_CHANCE = 0.7
SOLID_CHANCE = 0.85
SOLID_PRACTICE = 3
MAX_RESOURCES = 8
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
        out = {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "title": row["title"],
            "summary": row["summary"],
            "origin": row["origin"],
            "seed_id": row["seed_id"],
            "state": row["state"],
            "counts": counts,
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
        node = next(n for n in nodes if n["id"] == node_id)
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
) -> str:
    """Store a proposed map from nodes {key, title, why, needs, match?, labs?, general?,
    resources?}; the order given is the teaching order, fixed so prerequisites come first."""
    problems = check_graph(nodes)
    if problems:
        raise DomainError("invalid", "; ".join(problems))
    by_key = {n["key"]: n for n in nodes}
    order = topological(nodes) or [n["key"] for n in nodes]
    now = stamp(clock.now())
    map_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO learning_maps (id, owner_id, workspace_id, title, summary, origin, seed_id,"
        " job_id, state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?)",
        (map_id, ctx.owner_id, workspace_id, title[:200], summary[:1000], origin, seed_id, job_id,
         now, now),
    )  # fmt: skip
    ids = {}
    for position, key in enumerate(order):
        n = by_key[key]
        ids[key] = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO map_nodes (id, owner_id, map_id, key, title, why, position, match_json,"
            " labs_json, general) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ids[key], ctx.owner_id, map_id, key, n["title"][:200], n.get("why", "")[:500],
             position, json.dumps(n.get("match", [])), json.dumps(n.get("labs", [])),
             int(bool(n.get("general")))),
        )  # fmt: skip
        for i, r in enumerate(n.get("resources", [])[:MAX_RESOURCES]):
            conn.execute(
                "INSERT INTO map_resources (node_id, position, kind, source_id, location_id, url,"
                " label, title) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ids[key], i, r["kind"], r.get("source_id"), r.get("location_id"), r.get("url"),
                 r.get("label", "")[:80], r.get("title", "")[:200]),
            )  # fmt: skip
    for n in nodes:
        for need in n.get("needs", []):
            conn.execute(
                "INSERT INTO map_edges (map_id, node_id, needs_id) VALUES (?, ?, ?)",
                (map_id, ids[n["key"]], ids[need]),
            )
    return map_id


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
    today = owner_today(conn, ctx, clock)
    zone = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()[0]
    rows = conn.execute(
        "SELECT * FROM map_nodes WHERE map_id = ? ORDER BY position", (map_id,)
    ).fetchall()
    needs: dict[str, list[str]] = {}
    for e in conn.execute("SELECT node_id, needs_id FROM map_edges WHERE map_id = ?", (map_id,)):
        needs.setdefault(e["node_id"], []).append(e["needs_id"])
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
                "status": r["status"],
                "general": bool(r["general"]),
                "needs": needs.get(r["id"], []),
                "labs": json.loads(r["labs_json"]),
                "resources": resources,
                "evidence": evidence,
                "suggestion": suggestion(r["status"], evidence["state"]),
            }
        )
    return nodes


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
                    (on, "mistake" if result == "wrong" else "strength", item["question"][:120])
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
        "SELECT created_at, outcome, question FROM learn_checks WHERE node_id = ? AND owner_id = ?",
        (node_id, ctx.owner_id),
    ):
        # A Learn-mode check: right is a strength, wrong a mistake, partly is practice only.
        kind = {"right": "strength", "wrong": "mistake"}.get(check["outcome"], "partly")
        events.append((day(check["created_at"]), kind, check["question"][:120]))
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
        len(events) >= SOLID_PRACTICE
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


def done(node: dict) -> bool:
    return node["status"] in ("solid", "skip")


def next_up(nodes: list[dict]) -> dict | None:
    """What to work on next: a topic he is learning first, then the first new topic, in
    teaching order, whose prerequisites are solid or skipped."""
    by_id = {n["id"]: n for n in nodes}
    for n in nodes:
        if n["status"] == "learning":
            return {"id": n["id"], "title": n["title"], "why": "You're learning this now."}
    for n in nodes:
        if done(n):
            continue
        if all(done(by_id[x]) for x in n["needs"] if x in by_id):
            missing = [by_id[x]["title"] for x in n["needs"] if x in by_id]
            why = "Its prerequisites are done." if missing else "It comes first in this map."
            return {"id": n["id"], "title": n["title"], "why": why}
    return None


def learner_summary(node: dict, nodes: list[dict]) -> str:
    """What a tutor should know before teaching this topic (Khanmigo's lesson: recent attempts
    and unmastered prerequisites help; raw logs don't)."""
    by_id = {n["id"]: n for n in nodes}
    ev = node["evidence"]
    lines = [f"Topic: {node['title']}. His status: {node['status']}; the evidence: {ev['words']}."]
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
        and (not done(by_id[x]) or by_id[x]["evidence"]["state"] in ("shaky", "fading"))
    ]
    if weak:
        lines.append(
            "Prerequisites not yet solid: " + ", ".join(weak)
            + ". Check these briefly first, with a question each, before going on."
        )  # fmt: skip
    return "\n".join(lines)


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
