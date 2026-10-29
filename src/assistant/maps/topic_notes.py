"""Notes for one map topic (map-from-a-goal plan, part 2).

A topic's notes are made by the notes engine from the topic's own sources: the sections the
map cites for it, and the ones search finds in his material. A topic with none (a map made
from a goal is all general knowledge) first gets pages: web search (SearXNG first, free)
offers a few, he picks which to keep, and each one he keeps is saved as a source and added to
the topic's resources. The note is then estimated and made like any other, with the topic as
its focus, and stays linked to the topic, so Learn mode, the graph and recall all find it.
"""

from __future__ import annotations

import sqlite3

from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.maps.service import MAX_RESOURCES
from assistant.notes import engine

MAX_PAGES = 5
MAX_SAVE = 3


class TopicNotes:
    def __init__(self, db: Database, maps, notes, research, web) -> None:
        self.db = db
        self.maps = maps
        self.notes = notes
        self.research = research
        self.web = web

    def source_ids(self, ctx: OwnerContext, node_id: str) -> list[str]:
        """The topic's sources, its own first, at most what one note reads."""
        node = self.maps.node(ctx, node_id)
        ids = list(dict.fromkeys(
            r["source_id"] for r in node["resources"] if r["kind"] == "location" and r["source_id"]
        ))  # fmt: skip
        with self.db.read() as conn:
            # Search can also find his notes; only sources feed the notes engine.
            known = (
                {
                    r["id"]
                    for r in conn.execute(
                        f"SELECT id FROM sources WHERE owner_id = ? AND state = 'active'"
                        f" AND id IN ({','.join('?' * len(ids))})",
                        (ctx.owner_id, *ids),
                    )
                }
                if ids
                else set()
            )
        return [i for i in ids if i in known][: engine.MAX_SOURCES]

    async def find_pages(self, ctx: OwnerContext, node_id: str, request_id: str) -> dict:
        """Pages to learn the topic from, for him to choose; nothing is saved yet."""
        node = self.maps.node(ctx, node_id)
        with self.db.read() as conn:
            map_title = conn.execute(
                "SELECT title FROM learning_maps WHERE id = ?", (node["map_id"],)
            ).fetchone()["title"]
        above = " ".join(p["title"] for p in node["path"][-1:])
        query = " ".join(x for x in (node["title"], above or map_title, "explained") if x)
        found = await self.web.search(ctx, query, f"topic-pages:{request_id}")
        saved = self._saved_urls(ctx, node["workspace_id"])
        return {
            "query": query,
            "engine": found["engine"],
            "pages": [{**r, "saved": r["url"] in saved} for r in found["results"][:MAX_PAGES]],
        }

    async def save_pages(
        self, ctx: OwnerContext, node_id: str, urls: list[str], request_id: str
    ) -> dict:
        """Save the pages he picked as sources and add them to the topic's resources."""
        urls = list(dict.fromkeys(u.strip() for u in urls if isinstance(u, str) and u.strip()))
        if not urls or len(urls) > MAX_SAVE:
            raise DomainError("invalid", f"Pick one to {MAX_SAVE} pages.")
        node = self.maps.node(ctx, node_id)
        saved, failed = [], []
        for i, url in enumerate(urls):
            try:
                page = await self.research.save_url(
                    ctx, node["workspace_id"], url, f"{request_id}:{i}"
                )
            except DomainError as exc:
                failed.append({"url": url, "message": exc.message})
                continue
            self._add_resource(ctx, node_id, page)
            saved.append({k: page[k] for k in ("source_id", "name", "url")})
        return {"saved": saved, "failed": failed, "topic": self.maps.node(ctx, node_id)}

    def estimate(self, ctx: OwnerContext, node_id: str) -> dict:
        ids = self.source_ids(ctx, node_id)
        if not ids:
            return {"sources": 0, "needs_pages": True}
        node = self.maps.node(ctx, node_id)
        return {
            "sources": len(ids),
            "needs_pages": False,
            **self.notes.estimate(ctx, node["workspace_id"], ids),
        }

    def make(
        self, ctx: OwnerContext, node_id: str, request_id: str, length: str = "standard"
    ) -> dict:
        ids = self.source_ids(ctx, node_id)
        if not ids:
            raise DomainError(
                "invalid", "This topic has no sources yet. Find pages for it, or add a source."
            )
        node = self.maps.node(ctx, node_id)
        above = " > ".join(p["title"] for p in node["path"])
        focus = f"{node['title']}{f' (part of {above})' if above else ''}: {node['why']}"
        job = self.notes.make(
            ctx, node["workspace_id"], ids, request_id, focus=focus[:500], length=length,
            map_node_id=node_id,
        )  # fmt: skip
        return {"job": job.to_json()}

    def _saved_urls(self, ctx: OwnerContext, workspace_id: str) -> set[str]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT json_extract(origin_json, '$.url') AS url,"
                " json_extract(origin_json, '$.final_url') AS final FROM sources"
                " WHERE owner_id = ? AND state = 'active'",
                (ctx.owner_id,),
            ).fetchall()
        return {u for r in rows for u in (r["url"], r["final"]) if u}

    def _add_resource(self, ctx: OwnerContext, node_id: str, page: dict) -> None:
        with self.db.write() as conn:
            first = _first_location(conn, page["source_id"])
            if first is None:
                return
            have = conn.execute(
                "SELECT COUNT(*) FROM map_resources WHERE node_id = ?", (node_id,)
            ).fetchone()[0]
            if (
                have >= MAX_RESOURCES
                or conn.execute(
                    "SELECT 1 FROM map_resources WHERE node_id = ? AND source_id = ?",
                    (node_id, page["source_id"]),
                ).fetchone()
            ):
                return
            position = conn.execute(
                "SELECT COALESCE(MAX(position) + 1, 0) FROM map_resources WHERE node_id = ?",
                (node_id,),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO map_resources (node_id, position, kind, source_id, location_id, url,"
                " label, title) VALUES (?, ?, 'location', ?, ?, ?, ?, ?)",
                (node_id, position, page["source_id"], first, page["url"], "saved page",
                 page["name"][:200]),
            )  # fmt: skip
            conn.execute("UPDATE map_nodes SET general = 0 WHERE id = ?", (node_id,))


def _first_location(conn: sqlite3.Connection, source_id: str) -> str | None:
    row = conn.execute(
        "SELECT c.location_id FROM source_chunks c JOIN sources s ON s.id = c.source_id"
        " WHERE s.id = ? AND c.revision_id = s.current_revision_id ORDER BY c.ordinal LIMIT 1",
        (source_id,),
    ).fetchone()
    return row["location_id"] if row else None
