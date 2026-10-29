"""What memory puts in front of a turn (memory research R6): a small sketch, plus recall.

Two tiers, after MemGPT/Letta's core memory and chatty's sketch and board:

- The **sketch** is at most SKETCH_SIZE memories, the ones that matter most: pinned, the ones he
  came back to in later sessions (lasting), the most used, and the newest. It sits in the
  cached slow layer and changes only when it is refreshed (after a session's memory pass, or
  when he edits, pins, forgets or confirms a memory), so it costs no cache misses per turn.
- **Recall** adds up to RECALL_SIZE more memories that match this message, by key words and,
  when a local embedding model is on, by meaning. It runs in a few milliseconds and calls no
  model. A memory his own message matched is `direct`: if the reply uses it, that counts as a
  return (continuity/memory.note_use).

Only live memories take part: not forgotten, not retired, and not past `valid_until`. Personal
(Me) memories reach a turn only where continuity allows them. With few memories everything
fits in the sketch, which is what the app did before this round.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from assistant.continuity.memory import LIVE, freshness, key_words, lasting
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.retrieval import embeddings

SKETCH_SIZE = 12
SKETCH_CHARS = 1_600  # about 250 words
RECALL_SIZE = 5
# Stored ranking: more than a scope shows, so the Me space and each workspace still fill up.
STORED = 40
# A meaning-only match needs to be clearly close and clearly ahead of the next one, so a vague
# message doesn't pull in a confident wrong memory (chatty's recall_bench rule).
MEANING_FLOOR = 0.55
MEANING_LEAD = 0.08


# A hypothesis past its review time is expired (companion C1): out of every turn until he
# confirms it again.
NOT_EXPIRED = (
    "NOT (basis = 'assistant_hypothesis' AND review_after IS NOT NULL AND review_after <= ?)"
)


def _scope_sql(personal: bool) -> str:
    return (
        f"SELECT * FROM memory_records WHERE owner_id = ? AND {LIVE} AND {NOT_EXPIRED}"
        " AND (valid_until IS NULL OR valid_until >= ?)"
        " AND (workspace_id IS NULL OR workspace_id IS ?)"
        + ("" if personal else " AND personal = 0")
    )


def rank(row: sqlite3.Row, today: date) -> float:
    """How much a memory belongs in the background of every turn."""
    score = 0.0
    if row["pinned"]:
        score += 4
    if lasting(row):
        score += 2
    score += min(row["returns"], 4) * 0.5 + min(row["uses"], 10) * 0.1
    if row["kind"] in ("preference", "difficulty"):
        score += 0.4
    made = date.fromisoformat(row["created_at"][:10])
    score += max(0.0, 1.0 - (today - made).days / 90)
    if row["event_on"]:
        # A dated memory matters most near its date.
        gap = abs((date.fromisoformat(row["event_on"]) - today).days)
        score += max(0.0, 1.0 - gap / 14)
    return score


def refresh_sketch(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock, today: date) -> list:
    """Re-rank every live memory and store the order. Called after a memory pass and after an
    owner's change, never per turn."""
    rows = conn.execute(
        f"SELECT * FROM memory_records WHERE owner_id = ? AND {LIVE} AND {NOT_EXPIRED}"
        " AND (valid_until IS NULL OR valid_until >= ?)",
        (ctx.owner_id, stamp(clock.now()), today.isoformat()),
    ).fetchall()
    ordered = [r["id"] for r in sorted(rows, key=lambda r: (-rank(r, today), r["created_at"]))]
    ordered = ordered[:STORED * 4]
    now = stamp(clock.now())
    conn.execute(
        "INSERT INTO memory_settings (owner_id, sketch_json, sketch_at, updated_at)"
        " VALUES (?, ?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET"
        " sketch_json = excluded.sketch_json, sketch_at = excluded.sketch_at,"
        " updated_at = excluded.updated_at",
        (ctx.owner_id, json.dumps(ordered), now, now),
    )
    return ordered


def sketch(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    workspace_id: str | None,
    personal: bool,
    today: date,
    clock: Clock,
) -> list[dict]:
    """The sketch for one scope, in stored order. Memories saved since the last refresh are
    appended (newest last) until the next refresh ranks them."""
    stored = conn.execute(
        "SELECT sketch_json FROM memory_settings WHERE owner_id = ?", (ctx.owner_id,)
    ).fetchone()
    order = json.loads(stored["sketch_json"]) if stored else []
    position = {record_id: i for i, record_id in enumerate(order)}
    rows = conn.execute(
        _scope_sql(personal), (ctx.owner_id, stamp(clock.now()), today.isoformat(), workspace_id)
    ).fetchall()
    rows.sort(key=lambda r: (position.get(r["id"], len(order)), r["created_at"], r["id"]))
    picked, used = [], 0
    for row in rows:
        if len(picked) >= SKETCH_SIZE:
            break
        if used + len(row["text"]) > SKETCH_CHARS and picked:
            continue
        picked.append(item(row, clock=clock))
        used += len(row["text"])
    return picked


def recall(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    workspace_id: str | None,
    personal: bool,
    today: date,
    message: str,
    *,
    clock: Clock,
    exclude: set[str],
    embedder: embeddings.Embedder | None = None,
) -> list[dict]:
    """Up to RECALL_SIZE memories outside the sketch that this message is about."""
    words = key_words(message)
    rows = [
        r
        for r in conn.execute(
            _scope_sql(personal),
            (ctx.owner_id, stamp(clock.now()), today.isoformat(), workspace_id),
        )
        if r["id"] not in exclude
    ]
    if not rows or not message.strip():
        return []
    by_id = {r["id"]: r for r in rows}
    def matches(row) -> int:
        # Two shared key words, or all of them when the memory or the message has fewer.
        own = key_words(row["text"])
        shared = len(words & own)
        return shared if shared and shared >= min(2, len(own), len(words)) else 0

    keyword = sorted(
        (r for r in rows if matches(r)), key=lambda r: (-matches(r), r["created_at"])
    )
    keyword_ids = [r["id"] for r in keyword]
    close: list[str] = []
    vector = embeddings.query_vector(embedder, message) if embedder is not None else None
    if vector is not None:
        visible = ",".join("?" * len(by_id))
        found = embeddings.nearest(
            conn, embedder.model, vector,
            f"SELECT 'memory' AS kind, id AS item_key FROM memory_records WHERE id IN ({visible})",
            tuple(by_id), RECALL_SIZE * 2,
        )  # fmt: skip
        for i, (key, score) in enumerate(found):
            runner_up = found[i + 1][1] if i + 1 < len(found) else 0.0
            if key in keyword_ids or (score >= MEANING_FLOOR and score - runner_up >= MEANING_LEAD):
                close.append(key)
            elif i == 0:
                break  # the best one isn't clearly ahead; nothing below it is either
    order = embeddings.fuse(keyword_ids, close) if close else keyword_ids
    return [item(by_id[key], direct=True, clock=clock) for key in order[:RECALL_SIZE]]


def item(row: sqlite3.Row, *, direct: bool = False, clock: Clock | None = None) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "text": row["text"],
        "personal": bool(row["personal"]),
        "event_on": row["event_on"],
        "valid_until": row["valid_until"],
        "basis": row["basis"],
        "freshness": freshness(row, clock) if clock is not None else None,
        "review_after": row["review_after"],
        "last_confirmed_at": row["last_confirmed_at"],
        "as_of": row["updated_at"][:10],
        "direct": direct,
    }


def line(memory: dict, today: date | None) -> str:
    """One prompt line, with dates written out (never "last week") and the memory's basis and
    freshness (companion C1) so the model knows how far to trust it."""
    text = f"- {memory['text']}"
    notes = []
    if memory.get("event_on"):
        when = _when(memory["event_on"], today) if today else ""
        notes.append(f"about {_long(memory['event_on'])}{when}")
    if memory.get("valid_until"):
        notes.append(f"matters until {_long(memory['valid_until'])}")
    if memory.get("as_of"):
        notes.append(f"as of {_long(memory['as_of'])}")
    notes.append(f"basis: {memory.get('basis') or 'legacy_unknown'}")
    notes.append(f"freshness: {memory.get('freshness') or 'unknown'}")
    return text + f" ({'; '.join(notes)})"


def _long(iso: str) -> str:
    day = date.fromisoformat(iso[:10])
    return f"{day.day} {day.strftime('%b %Y')}"


def _when(iso: str, today: date) -> str:
    gap = (date.fromisoformat(iso[:10]) - today).days
    if gap == 0:
        return ", today: you don't know yet how it went"
    if gap < 0:
        return ", already past: don't assume how it went"
    return ""
