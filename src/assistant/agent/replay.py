"""Replay a stored chat call on a model or prompt of your choice (foundations step 0.3).

    python -m assistant replay                      list recent turns that have traces
    python -m assistant replay TURN [--round N] [--model NAME] [--stable-file FILE]
    python -m assistant replay --study [RUN] [--round N] [--model NAME]
                                                    the same for a Study Coach run

The stored request is sent again, as it was, to the model you name (default: the one that
answered). Nothing is written to the database and no turn is changed. A paid model needs
--allow-paid, since a replay is not counted against the budget. This is how a past turn
that went wrong becomes a test, and how a model is chosen on your own conversations.
"""

from __future__ import annotations

import asyncio
import dataclasses
import time
from pathlib import Path

from assistant.agent.catalog import Catalog
from assistant.agent.contracts import ModelRequest, SystemBlock
from assistant.agent.providers import Ports
from assistant.agent.trace import TraceStore
from assistant.config import Settings
from assistant.core.clock import SystemClock
from assistant.core.db import Database
from assistant.lifecycle.backup import database_path


class ReplayError(Exception):
    pass


def open_traces(settings: Settings) -> tuple[Database, TraceStore]:
    db = Database(database_path(settings))
    return db, TraceStore(db, SystemClock())


def recent(db: Database, limit: int = 20) -> list[dict]:
    with db.read() as conn:
        rows = conn.execute(
            "SELECT t.turn_id, MIN(t.created_at) AS at, COUNT(*) AS calls,"
            " GROUP_CONCAT(DISTINCT t.model) AS models, u.text AS asked"
            " FROM turn_traces t JOIN turns n ON n.id = t.turn_id"
            " JOIN messages u ON u.id = n.user_message_id"
            " GROUP BY t.turn_id ORDER BY at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


async def _run(model, request: ModelRequest) -> dict:
    out = {"text": "", "tool_calls": [], "usage": None, "failure": None, "stop_reason": None}
    started = time.monotonic()
    first = None
    async for event in model.stream(request):
        if event.type == "text_delta":
            if first is None:
                first = time.monotonic() - started
            out["text"] += event.payload.get("text", "")
        elif event.type == "tool_call":
            out["tool_calls"].append(event.payload)
        elif event.type == "usage":
            out["usage"] = event.payload
        elif event.type == "completed":
            out["stop_reason"] = event.payload.get("stop_reason")
        elif event.type == "failed":
            out["failure"] = event.payload
    out["first_token_ms"] = round(first * 1000) if first is not None else None
    out["total_ms"] = round((time.monotonic() - started) * 1000)
    return out


async def replay(
    settings: Settings,
    store: TraceStore,
    turn_id: str,
    *,
    round_no: int = 0,
    model_name: str | None = None,
    stable_file: Path | None = None,
    allow_paid: bool = False,
) -> dict:
    calls = store.calls(turn_id)
    if not calls:
        raise ReplayError(f"no stored calls for turn {turn_id} (traces are kept 30 days)")
    call = next((c for c in calls if c["round"] == round_no), None)
    if call is None:
        raise ReplayError(f"the turn has rounds {[c['round'] for c in calls]}, not {round_no}")
    catalog = Catalog.from_settings(settings)
    try:
        entry = catalog.resolve(model_name or call["model"])
    except ValueError as exc:
        raise ReplayError(str(exc)) from exc
    if not entry.free and not allow_paid:
        raise ReplayError(f"{entry.label} is a paid model: add --allow-paid to replay on it")
    if reason := catalog.unavailable(entry):
        raise ReplayError(reason)
    request: ModelRequest = call["request"]
    if stable_file is not None:
        text = await asyncio.to_thread(stable_file.read_text, encoding="utf-8")
        kept = [b for b in request.system if b.layer != "stable"]
        request = dataclasses.replace(request, system=[SystemBlock(text, "stable"), *kept])
    model = Ports(catalog).get(entry, "conversation")
    now = await _run(model, request)
    return {
        "stored": {"model": call["model"], **call["reply"]},
        "replayed": {"model": entry.id, **now},
    }


def format_result(result: dict) -> str:
    lines = []
    for label in ("stored", "replayed"):
        part = result[label]
        timing = ""
        if part.get("total_ms") is not None:
            first = part.get("first_token_ms")
            timing = f" · first word {first} ms" if first is not None else ""
            timing += f" · {part['total_ms']} ms"
        lines.append(f"=== {label}: {part['model']}{timing}")
        if part.get("failure"):
            lines.append(f"FAILED: {part['failure']}")
        if part.get("tool_calls"):
            lines.append("tool calls: " + ", ".join(c["name"] for c in part["tool_calls"]))
        lines.append((part.get("text") or "").strip() or "(no text)")
        lines.append("")
    return "\n".join(lines)
