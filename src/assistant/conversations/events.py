"""Stored turn events and their wire format.

Every event a client sees is first written to `turn_events` with the next `seq` for its
turn, inside a write transaction; readers only ever read stored rows. Non-terminal events
are written only while the turn is running, so text that arrives after a stop is dropped.
"""

from __future__ import annotations

import json
import sqlite3

TERMINAL = {"completed": "completed", "stopped": "stopped", "error": "failed"}
EVENT_TYPES = {"accepted", "text_delta", "tool_activity", *TERMINAL}


def append(
    conn: sqlite3.Connection, owner_id: str, turn_id: str, type_: str, payload: dict, at: str
) -> int:
    if type_ not in EVENT_TYPES:
        raise ValueError(f"unknown turn event type: {type_}")
    seq = conn.execute(
        "UPDATE turns SET last_seq = last_seq + 1 WHERE id = ? AND owner_id = ? RETURNING last_seq",
        (turn_id, owner_id),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO turn_events (turn_id, seq, owner_id, type, payload_json, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (turn_id, seq, owner_id, type_, json.dumps(payload, ensure_ascii=False), at),
    )
    return seq


def read_after(conn: sqlite3.Connection, owner_id: str, turn_id: str, after_seq: int) -> list[dict]:
    rows = conn.execute(
        "SELECT seq, type, payload_json FROM turn_events"
        " WHERE turn_id = ? AND owner_id = ? AND seq > ? ORDER BY seq",
        (turn_id, owner_id, after_seq),
    ).fetchall()
    return [
        {
            "turn_id": turn_id,
            "seq": row["seq"],
            "type": row["type"],
            "payload": json.loads(row["payload_json"]),
        }
        for row in rows
    ]


def received_text(conn: sqlite3.Connection, turn_id: str) -> str:
    rows = conn.execute(
        "SELECT payload_json FROM turn_events WHERE turn_id = ? AND type = 'text_delta'"
        " ORDER BY seq",
        (turn_id,),
    ).fetchall()
    return "".join(json.loads(row["payload_json"])["text"] for row in rows)


def sse_frame(event: dict) -> str:
    data = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event['seq']}\nevent: {event['type']}\ndata: {data}\n\n"
