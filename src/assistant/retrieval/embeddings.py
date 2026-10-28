"""Search by meaning: local embeddings beside the keyword indexes.

Every chunk of a current source or note revision, and every finished chat message, gets one
vector from a local embedding model (Ollama, `nomic-embed-text` by default, free and on the
Mac). Search then ranks by keywords and by meaning and merges the two lists by rank
(reciprocal rank fusion), so "how do threads wait for each other" finds a note titled
"join() and CountDownLatch" that shares no words with the question.

Embeddings are an addition, never a dependency: with the model off, not pulled, or Ollama
stopped, search is exactly the keyword search it was. The `retrieval.embed` periodic task
fills in missing vectors a batch at a time; a query embeds only the query itself.

Vectors are normalised float32, stored as bytes. One person's library is a few thousand
chunks, so a plain scan of the visible ones is fast enough and needs no vector index.
"""

from __future__ import annotations

import logging
import math
import sqlite3
import time
from array import array
from collections.abc import Iterable
from operator import mul
from typing import Protocol

import httpx2

from assistant.config import Settings
from assistant.core.clock import Clock, stamp
from assistant.core.db import Database

log = logging.getLogger(__name__)

DEFAULT_MODEL = "nomic-embed-text"
BATCH = 32
# Chunks are short; this keeps one odd giant chunk from stalling a batch.
MAX_CHARS = 4_000
# Below this cosine similarity a chunk is not "about" the query at all.
MIN_SIMILARITY = 0.45
# How long a failed call keeps the embedder quiet, so search never waits on a dead server.
COOLDOWN_SECONDS = 60.0
# Reciprocal rank fusion constant (the usual 60).
RRF_K = 60
KINDS = ("source", "note", "message")


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]] | None:
        """One vector per text, or None when the model can't answer right now."""
        ...


class OllamaEmbedder:
    """Ollama's /api/embed. nomic models want a task prefix on each text."""

    def __init__(self, url: str, model: str = DEFAULT_MODEL, client=None) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self._client = client
        self._quiet_until = 0.0

    def _prefix(self, query: bool) -> str:
        if "nomic" not in self.model:
            return ""
        return "search_query: " if query else "search_document: "

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]] | None:
        if not texts or time.monotonic() < self._quiet_until:
            return None
        prefix = self._prefix(query)
        body = {"model": self.model, "input": [prefix + t[:MAX_CHARS] for t in texts]}
        client = self._client or httpx2.Client(timeout=httpx2.Timeout(30.0, connect=1.0))
        try:
            response = client.post(f"{self.url}/api/embed", json=body)
            response.raise_for_status()
            vectors = response.json()["embeddings"]
            if len(vectors) != len(texts):
                raise ValueError("wrong number of embeddings")
            return vectors
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.info("embeddings unavailable for %ss: %s", COOLDOWN_SECONDS, exc)
            self._quiet_until = time.monotonic() + COOLDOWN_SECONDS
            return None
        finally:
            if self._client is None:
                client.close()


_embedder: Embedder | None = None


def configure(embedder: Embedder | None) -> None:
    """Set the process's embedder (create_app and the worker do; tests pass a fake)."""
    global _embedder
    _embedder = embedder


def current() -> Embedder | None:
    return _embedder


def build(settings: Settings) -> Embedder | None:
    model = settings.embeddings_model
    if not model or model == "off":
        return None
    return OllamaEmbedder(settings.ollama_url, model)


# Vectors


def pack(vector: Iterable[float]) -> bytes:
    values = array("f", vector)
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return array("f", (v / norm for v in values)).tobytes()


def unpack(blob: bytes) -> array:
    values = array("f")
    values.frombytes(blob)
    return values


def similarity(a: array, b: array) -> float:
    return sum(map(mul, a, b)) if len(a) == len(b) else 0.0


def fuse(*rankings: list, k: int = RRF_K) -> list:
    """Merge ranked lists of keys by reciprocal rank; ties keep first-seen order."""
    scores: dict = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking):
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=lambda key: -scores[key])


# Storage


# Vectors are keyed by what they describe, never by a reusable row number: a chunk by its
# revision and location (immutable), a message by its ID.
CHUNK_KEY = "c.revision_id || ':' || c.location_id"


def missing(conn: sqlite3.Connection, model: str, limit: int) -> list[tuple[str, str, str, str]]:
    """(kind, key, owner, text) for current chunks and finished messages without a vector."""
    rows = conn.execute(
        f"SELECT 'source' AS kind, {CHUNK_KEY} AS item_key, c.owner_id,"
        # The document's title and heading path go with the text: "where" is meaning too.
        " s.name || char(10) || c.heading || char(10) || c.text AS text"
        " FROM source_chunks c JOIN sources s ON s.id = c.source_id"
        " WHERE c.revision_id = s.current_revision_id AND s.state = 'active'"
        " AND NOT EXISTS (SELECT 1 FROM chunk_embeddings e WHERE e.kind = 'source'"
        f"  AND e.item_key = {CHUNK_KEY} AND e.model = ?)"
        f" UNION ALL SELECT 'note', {CHUNK_KEY}, c.owner_id,"
        " n.title || char(10) || c.heading || char(10) || c.text"
        " FROM note_chunks c JOIN library_nodes n ON n.id = c.note_id"
        " WHERE c.revision_id = n.current_revision_id"
        " AND NOT EXISTS (SELECT 1 FROM chunk_embeddings e WHERE e.kind = 'note'"
        f"  AND e.item_key = {CHUNK_KEY} AND e.model = ?)"
        " UNION ALL SELECT 'message', m.id, m.owner_id, m.text FROM messages m"
        " WHERE m.state = 'complete' AND length(m.text) >= 12"
        " AND NOT EXISTS (SELECT 1 FROM chunk_embeddings e WHERE e.kind = 'message'"
        "  AND e.item_key = m.id AND e.model = ?)"
        " LIMIT ?",
        (model, model, model, limit),
    ).fetchall()
    return [(r["kind"], r["item_key"], r["owner_id"], r["text"]) for r in rows]


def index_some(db: Database, clock: Clock, embedder: Embedder, limit: int = BATCH) -> int:
    """Embed up to `limit` items that have no vector yet. Returns how many were stored."""
    with db.read() as conn:
        todo = missing(conn, embedder.model, limit)
    if not todo:
        prune(db, embedder.model)
        return 0
    vectors = embedder.embed([text for *_, text in todo])
    if vectors is None:
        return 0
    now = stamp(clock.now())
    with db.write() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO chunk_embeddings (kind, item_key, owner_id, model, vector,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (kind, key, owner, embedder.model, pack(vector), now)
                for (kind, key, owner, _), vector in zip(todo, vectors, strict=True)
            ],
        )
    return len(todo)


def prune(db: Database, model: str) -> None:
    """Drop vectors of revisions and messages that are gone, and of other models."""
    with db.write() as conn:
        conn.execute("DELETE FROM chunk_embeddings WHERE model != ?", (model,))
        conn.execute(
            "DELETE FROM chunk_embeddings WHERE kind = 'message'"
            " AND item_key NOT IN (SELECT id FROM messages)"
        )
        # Only current revisions are searched, so older revisions' vectors go too.
        conn.execute(
            "DELETE FROM chunk_embeddings WHERE kind = 'source' AND item_key NOT IN"
            f" (SELECT {CHUNK_KEY} FROM source_chunks c JOIN sources s ON s.id = c.source_id"
            "  WHERE c.revision_id = s.current_revision_id AND s.state = 'active')"
        )
        conn.execute(
            "DELETE FROM chunk_embeddings WHERE kind = 'note' AND item_key NOT IN"
            f" (SELECT {CHUNK_KEY} FROM note_chunks c JOIN library_nodes n ON n.id = c.note_id"
            "  WHERE c.revision_id = n.current_revision_id)"
        )


def nearest(
    conn: sqlite3.Connection,
    model: str,
    query: array,
    candidates: str,
    params: tuple,
    limit: int,
) -> list[tuple[str, float]]:
    """(item_key, similarity) of the best `candidates` rows, best first, above the floor.

    `candidates` is a SELECT of `kind, item_key` rows the caller may see; vectors of other
    kinds, models or owners never take part."""
    rows = conn.execute(
        f"SELECT e.item_key, e.vector FROM chunk_embeddings e JOIN ({candidates}) v"
        " ON v.kind = e.kind AND v.item_key = e.item_key WHERE e.model = ?",
        (*params, model),
    ).fetchall()
    scored = [(row["item_key"], similarity(query, unpack(row["vector"]))) for row in rows]
    scored = [item for item in scored if item[1] >= MIN_SIMILARITY]
    scored.sort(key=lambda item: -item[1])
    return scored[:limit]


def query_vector(embedder: Embedder | None, text: str) -> array | None:
    if embedder is None or not text.strip():
        return None
    vectors = embedder.embed([text], query=True)
    return unpack(pack(vectors[0])) if vectors else None
