"""Scoped search over a workspace's sources and library notes.

Search reads only what the workspace can see: its uploads, the source folders linked to
it, and its own study guides and notes. Only current revisions of active, untrashed
documents are searched; older revisions stay resolvable through citations.

Two FTS5 indexes back every chunk: unicode61 (diacritics removed) for words, and
trigram for identifiers and partial words, so `HashMap` finds `ConcurrentHashMap`. The
owner's query is always treated as words, never as FTS syntax. Results come in tiers:
an exact title or ID match first, then chunks with every word, then partial-word
matches, then chunks with any word.

With a local embedding model (retrieval/embeddings.py), chunks are also ranked by meaning,
and everything after the exact matches is merged with the keyword tiers by rank. Without
one, search is the keyword search above, unchanged.

Context packing (agent/context.py, owned by the conversation engine) builds on
`context_chunks`: explicitly referenced locations first, then the best search hits, at
most six in all, each with the provenance a citation needs.
"""

from __future__ import annotations

import sqlite3
import unicodedata
from dataclasses import asdict, dataclass

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.library.service import note_is_live
from assistant.retrieval import diversity, embeddings
from assistant.retrieval.citations import lookup
from assistant.sources.service import VISIBLE_IN_WORKSPACE

MAX_CONTEXT_CHUNKS = 6
MAX_SEARCH_LIMIT = 20
MAX_TOKENS = 12
TRIGRAM_MIN = 3


@dataclass(frozen=True)
class SearchHit:
    source_id: str
    revision: str
    location_id: str
    heading: str
    text: str
    score: float
    # Where the hit lives: "source", "study_guide", or "my_note"; and its display title.
    kind: str = "source"
    title: str = ""
    page: int | None = None

    def to_json(self) -> dict:
        return asdict(self)


def tokens(query: str) -> list[str]:
    """Words of the query: letters, marks, and digits (so Devanagari words stay whole)."""
    words, current = [], []
    for char in unicodedata.normalize("NFKC", query):
        if unicodedata.category(char)[0] in "LMN" or char == "_":
            current.append(char)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return [w.lower() for w in words][:MAX_TOKENS]


def _quoted(words: list[str], joiner: str) -> str:
    # Each word is letters and digits only, so wrapping it in quotes is always literal.
    return joiner.join(f'"{w}"' for w in words)


_SOURCE_SELECT = (
    "SELECT c.id, c.source_id, c.revision_id, c.location_id, c.heading, c.text, c.page,"
    " s.name AS title, 'source' AS kind, bm25({index}) AS rank"
    " FROM {index} JOIN source_chunks c ON c.id = {index}.rowid"
    " JOIN sources s ON s.id = c.source_id"
    " WHERE {index} MATCH ? AND s.owner_id = ? AND s.state = 'active'"
    " AND c.revision_id = s.current_revision_id AND "
    + VISIBLE_IN_WORKSPACE
    + " ORDER BY rank LIMIT ?"
)
_NOTE_SELECT = (
    "SELECT c.id, c.note_id AS source_id, c.revision_id, c.location_id, c.heading, c.text,"
    " NULL AS page, n.title, n.kind, bm25({index}) AS rank"
    " FROM {index} JOIN note_chunks c ON c.id = {index}.rowid"
    " JOIN library_nodes n ON n.id = c.note_id"
    " WHERE {index} MATCH ? AND n.owner_id = ? AND n.workspace_id = ?"
    " AND c.revision_id = n.current_revision_id ORDER BY rank LIMIT ?"
)


# Visible current chunks of a workspace, as (kind, item_key) rows for embeddings.nearest.
_CANDIDATES = (
    f"SELECT 'source' AS kind, {embeddings.CHUNK_KEY} AS item_key"
    " FROM source_chunks c JOIN sources s ON s.id = c.source_id"
    " WHERE s.owner_id = ? AND s.state = 'active' AND c.revision_id = s.current_revision_id"
    " AND " + VISIBLE_IN_WORKSPACE + f" UNION ALL SELECT 'note', {embeddings.CHUNK_KEY}"
    " FROM note_chunks c JOIN library_nodes n ON n.id = c.note_id"
    " WHERE n.owner_id = ? AND n.workspace_id = ? AND c.revision_id = n.current_revision_id"
)


@dataclass(frozen=True)
class _AsHit:
    """A chunk already in the pack, in the shape diversity.pick compares."""

    text: str
    source_id: str


class RetrievalService:
    def __init__(
        self, db: Database, clock: Clock, embedder: embeddings.Embedder | None = None
    ) -> None:
        self.db = db
        self.clock = clock
        self._embedder = embedder

    @property
    def embedder(self) -> embeddings.Embedder | None:
        return self._embedder or embeddings.current()

    def search(
        self, ctx: OwnerContext, workspace_id: str, query: str, limit: int = 6
    ) -> list[SearchHit]:
        limit = max(1, min(limit, MAX_SEARCH_LIMIT))
        words = tokens(query)
        with self.db.read() as conn:
            _workspace(conn, ctx, workspace_id)
            if not words:
                return []
            # A few spare hits, so dropping repeats of the same text still fills the page.
            wide = min(limit * 2, MAX_SEARCH_LIMIT)
            found = self._search(conn, ctx, workspace_id, query, words, wide)
            hits = diversity.without_duplicates(found, text=lambda h: h.text)[:limit]
        if not hits:
            # Misses are kept so V2 can measure whether embeddings would help.
            with self.db.write() as conn:
                conn.execute(
                    "INSERT INTO retrieval_misses (owner_id, workspace_id, query, created_at)"
                    " VALUES (?, ?, ?, ?)",
                    (ctx.owner_id, workspace_id, query[:500], self.clock.now().isoformat()),
                )
        return hits

    def meaning_status(self, ctx: OwnerContext) -> dict:
        embedder = self.embedder
        if embedder is None:
            return {"model": None, "indexed": 0, "pending": 0}
        with self.db.read() as conn:
            indexed = conn.execute(
                "SELECT COUNT(*) FROM chunk_embeddings WHERE owner_id = ? AND model = ?",
                (ctx.owner_id, embedder.model),
            ).fetchone()[0]
            pending = sum(
                1
                for _, _, owner, _ in embeddings.missing(conn, embedder.model, 100_000)
                if owner == ctx.owner_id
            )
        return {"model": embedder.model, "indexed": indexed, "pending": pending}

    def context_chunks(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        query: str,
        refs: list[dict] | None = None,
        limit: int = MAX_CONTEXT_CHUNKS,
    ) -> list[dict]:
        """Chunks for a context pack, with provenance: explicit references, then search.

        A reference is {kind: "source_location", id, revision?, location_id} for one
        place, or {kind: "source"|"study_guide"|"my_note", id} for a whole document (its
        best-matching chunk). References that do not resolve are left out.
        """
        limit = max(1, min(limit, MAX_CONTEXT_CHUNKS))
        picked: list[dict] = []
        seen: set[tuple[str, str, str]] = set()

        def add(item: dict) -> None:
            key = (item["source_id"], item["revision"], item["location_id"])
            if key not in seen and len(picked) < limit:
                seen.add(key)
                picked.append(item)

        words = tokens(query)
        with self.db.read() as conn:
            _workspace(conn, ctx, workspace_id)
            for ref in refs or []:
                if not isinstance(ref, dict) or not isinstance(ref.get("id"), str):
                    continue
                if ref.get("kind") == "source_location" and isinstance(ref.get("location_id"), str):
                    found = lookup(conn, ctx, ref["id"], ref.get("revision"), ref["location_id"])
                    if found and self._visible(conn, ctx, workspace_id, found):
                        add({**found, "reason": "referenced"})
                elif ref.get("kind") in {"source", "study_guide", "my_note"}:
                    found = self._best_in(conn, ctx, workspace_id, ref["id"], words)
                    if found:
                        add({**found, "reason": "referenced"})
            if words and len(picked) < limit:
                # Three times as many candidates as places, then varied picks among them.
                wide = min(limit * 3, MAX_SEARCH_LIMIT)
                hits = self._search(conn, ctx, workspace_id, query, words, wide)
                chosen = diversity.pick(
                    hits,
                    limit - len(picked),
                    text=lambda h: h.text,
                    source=lambda h: h.source_id,
                    taken=[_AsHit(p["text"], p["source_id"]) for p in picked],
                )
                for hit in chosen:
                    found = lookup(conn, ctx, hit.source_id, hit.revision, hit.location_id)
                    if found:
                        add({**found, "reason": "search", "score": hit.score})
        return picked

    # Internals

    def _search(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        query: str,
        words: list[str],
        limit: int,
    ) -> list[SearchHit]:
        found: dict[tuple[str, int], SearchHit] = {}

        def take(rows: list[sqlite3.Row], tier: int) -> None:
            for row in rows:
                key = (row["kind"] == "source" and "s" or "n", row["id"])
                if key in found or len(found) >= limit:
                    continue
                if row["kind"] != "source" and not note_is_live(conn, row["source_id"]):
                    continue
                # Higher tiers always outrank lower ones; bm25 orders within a tier. FTS5's
                # bm25 is more negative for a better match, so a bigger |rank| scores higher.
                strength = abs(row["rank"] or 0)
                score = (4 - tier) + strength / (1 + strength)
                found[key] = SearchHit(
                    source_id=row["source_id"],
                    revision=row["revision_id"],
                    location_id=row["location_id"],
                    heading=row["heading"],
                    text=row["text"],
                    score=round(score, 6),
                    kind=row["kind"],
                    title=row["title"],
                    page=row["page"],
                )

        take(self._exact(conn, ctx, workspace_id, query.strip()), 0)
        take(self._match(conn, ctx, workspace_id, "fts", _quoted(words, " "), limit), 1)
        long_words = [w for w in words if len(w) >= TRIGRAM_MIN]
        if long_words and len(found) < limit:
            take(self._match(conn, ctx, workspace_id, "tri", _quoted(long_words, " "), limit), 2)
        if len(words) > 1 and len(found) < limit:
            take(self._match(conn, ctx, workspace_id, "fts", _quoted(words, " OR "), limit), 3)
        ranked = sorted(found.items(), key=lambda item: -item[1].score)
        meaning = self._by_meaning(conn, ctx, workspace_id, query, limit)
        if not meaning:
            return [hit for _, hit in ranked][:limit]
        # Exact title or ID matches stay first; the rest merge keyword and meaning by rank.
        exact = [key for key, hit in ranked if hit.score >= 4]
        keyword = [key for key, hit in ranked if hit.score < 4]
        limit, wanted = limit + len(meaning), limit  # room for every close chunk to compete
        take([row for _, row in meaning], 2)
        close = [key for key, _ in meaning if key in found]  # trashed notes drop out
        order = exact + [k for k in embeddings.fuse(keyword, close) if k not in exact]
        hits = []
        for position, key in enumerate(order[:wanted]):
            hit = found[key]
            score = hit.score if key in exact else round(3.0 - position * 0.01, 6)
            hits.append(SearchHit(**{**hit.to_json(), "score": score}))
        return hits

    def _by_meaning(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        query: str,
        limit: int,
    ) -> list[tuple[tuple[str, int], sqlite3.Row]]:
        """Chunks closest in meaning to the query, best first, as (search key, row)."""
        embedder = self.embedder
        vector = embeddings.query_vector(embedder, query) if query.strip() else None
        if vector is None:
            return []
        params = (ctx.owner_id, workspace_id, workspace_id, ctx.owner_id, workspace_id)
        close = embeddings.nearest(conn, embedder.model, vector, _CANDIDATES, params, limit * 2)
        out = []
        for item_key, _ in close:
            revision_id, location_id = item_key.split(":", 1)
            row = conn.execute(
                "SELECT c.id, c.source_id, c.revision_id, c.location_id, c.heading, c.text,"
                " c.page, s.name AS title, 'source' AS kind, 0 AS rank FROM source_chunks c"
                " JOIN sources s ON s.id = c.source_id"
                " WHERE c.revision_id = ? AND c.location_id = ?"
                " UNION ALL SELECT c.id, c.note_id, c.revision_id, c.location_id, c.heading,"
                " c.text, NULL, n.title, n.kind, 0 FROM note_chunks c"
                " JOIN library_nodes n ON n.id = c.note_id"
                " WHERE c.revision_id = ? AND c.location_id = ?",
                (revision_id, location_id, revision_id, location_id),
            ).fetchone()
            if row is not None:
                out.append(((row["kind"] == "source" and "s" or "n", row["id"]), row))
        return out

    @staticmethod
    def _match(
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        index: str,
        expression: str,
        limit: int,
    ) -> list[sqlite3.Row]:
        source_rows = conn.execute(
            _SOURCE_SELECT.format(index=f"source_chunks_{index}"),
            (expression, ctx.owner_id, workspace_id, workspace_id, limit),
        ).fetchall()
        # Fetch a few extra notes: trashed ones are dropped after the query.
        note_rows = conn.execute(
            _NOTE_SELECT.format(index=f"note_chunks_{index}"),
            (expression, ctx.owner_id, workspace_id, limit * 2),
        ).fetchall()
        return sorted([*source_rows, *note_rows], key=lambda r: r["rank"])

    @staticmethod
    def _exact(
        conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, query: str
    ) -> list[sqlite3.Row]:
        """The first chunk of any document whose title or ID is exactly the query."""
        if not query:
            return []
        sources = conn.execute(
            "SELECT c.id, c.source_id, c.revision_id, c.location_id, c.heading, c.text, c.page,"
            " s.name AS title, 'source' AS kind, 0 AS rank FROM sources s"
            " JOIN source_chunks c ON c.revision_id = s.current_revision_id AND c.ordinal = 0"
            " WHERE s.owner_id = ? AND s.state = 'active'"
            " AND (s.id = ? OR s.name = ? COLLATE NOCASE)"
            " AND " + VISIBLE_IN_WORKSPACE,
            (ctx.owner_id, query, query, workspace_id, workspace_id),
        ).fetchall()
        notes = conn.execute(
            "SELECT c.id, c.note_id AS source_id, c.revision_id, c.location_id, c.heading, c.text,"
            " NULL AS page, n.title, n.kind, 0 AS rank FROM library_nodes n"
            " JOIN note_chunks c ON c.revision_id = n.current_revision_id AND c.ordinal = 0"
            " WHERE n.owner_id = ? AND n.workspace_id = ?"
            " AND (n.id = ? OR n.title = ? COLLATE NOCASE)",
            (ctx.owner_id, workspace_id, query, query),
        ).fetchall()
        return [*sources, *notes]

    def _best_in(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        document_id: str,
        words: list[str],
    ) -> dict | None:
        """The chunk of one visible document that best matches the query (else its first)."""
        if words:
            for hit in self._search(conn, ctx, workspace_id, "", words, MAX_SEARCH_LIMIT):
                if hit.source_id == document_id:
                    return lookup(conn, ctx, hit.source_id, hit.revision, hit.location_id)
        for row in self._exact(conn, ctx, workspace_id, document_id):
            if row["source_id"] != document_id:
                continue
            if row["kind"] != "source" and not note_is_live(conn, document_id):
                continue
            return lookup(conn, ctx, row["source_id"], row["revision_id"], row["location_id"])
        return None

    @staticmethod
    def _visible(
        conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, found: dict
    ) -> bool:
        if found["kind"] == "source":
            row = conn.execute(
                "SELECT 1 FROM sources s WHERE s.id = ? AND s.owner_id = ? AND "
                + VISIBLE_IN_WORKSPACE,
                (found["source_id"], ctx.owner_id, workspace_id, workspace_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT 1 FROM library_nodes WHERE id = ? AND owner_id = ? AND workspace_id = ?",
                (found["source_id"], ctx.owner_id, workspace_id),
            ).fetchone()
        return row is not None


def _workspace(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ? AND archived_at IS NULL",
        (workspace_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That workspace was not found.")
