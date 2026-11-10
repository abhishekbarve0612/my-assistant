"""Turn traces: the exact request that went to the model on each call of a chat turn, and
the reply, kept for 30 days so a turn can be read back and replayed on another model or
prompt (`python -m assistant replay`).

A request is about 30 KB; compressed it is a few KB. Traces stay in the local database, are
removed with the turn, and are never exported (they hold whole prompts). Recording never
breaks a turn: a failure is logged and the turn goes on.
"""

from __future__ import annotations

import json
import logging
import zlib
from dataclasses import asdict
from datetime import timedelta

from assistant.agent.contracts import (
    ModelMessage,
    ModelRequest,
    SystemBlock,
    ToolDefinition,
)
from assistant.core.clock import Clock, stamp
from assistant.core.db import Database

log = logging.getLogger(__name__)

RETAIN = timedelta(days=30)


def request_to_json(request: ModelRequest) -> dict:
    data = asdict(request)
    data.pop("attribution", None)  # who the call was for never leaves the app
    return data


def request_from_json(data: dict) -> ModelRequest:
    return ModelRequest(
        system=[SystemBlock(**b) for b in data["system"]],
        messages=[ModelMessage(m["role"], m["content"]) for m in data["messages"]],
        max_output_tokens=data["max_output_tokens"],
        tier=data.get("tier", "conversation"),
        role=data.get("role", "tutor"),
        effort=data.get("effort"),
        tools=[ToolDefinition(**t) for t in data.get("tools") or []],
        server_tools=list(data.get("server_tools") or []),
        server_tool_uses=dict(data.get("server_tool_uses") or {}),
        tool_choice=data.get("tool_choice", "auto"),
        output_schema=data.get("output_schema"),
    )


def _pack(value: dict) -> bytes:
    return zlib.compress(json.dumps(value, ensure_ascii=False).encode("utf-8"), 6)


def _unpack(blob: bytes) -> dict:
    return json.loads(zlib.decompress(blob).decode("utf-8"))


class TraceStore:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock
        self._pruned_on: str | None = None

    def record(
        self,
        *,
        owner_id: str,
        turn_id: str,
        call_id: str,
        round_no: int,
        model: str,
        request: ModelRequest,
        reply: dict,
    ) -> None:
        try:
            payload = request_to_json(request)
            now = self.clock.now()
            with self.db.write() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO turn_traces (call_id, owner_id, turn_id, round,"
                    " model, tier, request_z, reply_z, request_chars, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        call_id,
                        owner_id,
                        turn_id,
                        round_no,
                        model,
                        request.tier,
                        _pack(payload),
                        _pack(reply),
                        len(json.dumps(payload, ensure_ascii=False)),
                        stamp(now),
                    ),
                )
                if self._pruned_on != now.date().isoformat():
                    self._pruned_on = now.date().isoformat()
                    conn.execute(
                        "DELETE FROM turn_traces WHERE created_at < ?", (stamp(now - RETAIN),)
                    )
        except Exception:
            log.exception("could not store the trace of call %s", call_id)

    def calls(self, turn_id: str) -> list[dict]:
        """The turn's stored calls, oldest first, each with its request and reply."""
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT call_id, round, model, tier, request_z, reply_z, request_chars,"
                " created_at FROM turn_traces WHERE turn_id = ? ORDER BY round",
                (turn_id,),
            ).fetchall()
        return [
            {
                "call_id": r["call_id"],
                "round": r["round"],
                "model": r["model"],
                "tier": r["tier"],
                "request": request_from_json(_unpack(r["request_z"])),
                "reply": _unpack(r["reply_z"]),
                "request_chars": r["request_chars"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
