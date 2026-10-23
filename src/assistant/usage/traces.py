"""Per-call traces of model work (V4 task H1).

Every model call, from a conversation turn or a background job, is recorded once when its
stream ends: who it was for, how big each part of the request was, how long it took, and
what the provider reported (input, output and cache tokens, and the charge). Budgets keep
their own records; traces exist to see where tokens go and to compare changes to the loop.

In demo mode there is no reported usage, so token figures are estimates from the request's
size (about four bytes a token) and are marked as such.
"""

from __future__ import annotations

import json
import statistics
import time
import uuid
from collections.abc import AsyncIterator, Mapping
from datetime import timedelta

from assistant.agent.contracts import ModelEvent, ModelPort, ModelRequest
from assistant.agent.costs import charge_from_usage, usage_parts
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database

BYTES_PER_TOKEN = 4


def request_sizes(request: ModelRequest) -> dict:
    """Bytes in each part of a request, as the provider would receive them."""
    tools = [[t.name, t.description, t.input_schema] for t in request.tools]
    return {
        "system_bytes": sum(len(b.text.encode()) for b in request.system),
        "tools_bytes": len(json.dumps(tools, ensure_ascii=False).encode()) if tools else 0,
        "messages_bytes": sum(
            len(json.dumps(m.content, ensure_ascii=False).encode()) for m in request.messages
        ),
        "tool_count": len(request.tools),
        "message_count": len(request.messages),
    }


class Traced:
    """Wraps a model so each call leaves a trace row. Calls without an owner are not traced."""

    def __init__(self, inner: ModelPort, db: Database, clock: Clock) -> None:
        self.inner = inner
        self.db = db
        self.clock = clock

    # Read through, since the primary chat model can change at runtime.
    @property
    def model(self) -> str:
        return self.inner.model

    @property
    def capabilities(self):
        return self.inner.capabilities

    def pinned(self) -> Traced:
        """The model a call will use now, still traced (see contracts.model_for)."""
        pin = getattr(self.inner, "pinned", None)
        return Traced(pin(), self.db, self.clock) if callable(pin) else self

    def __getattr__(self, name: str):
        return getattr(self.inner, name)

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        started, began = self.clock.now(), time.monotonic()
        usage: dict | None = None
        outcome = "cancelled"
        try:
            async for event in self.inner.stream(request):
                if event.type == "usage":
                    usage = event.payload
                elif event.type == "completed":
                    outcome = "ok"
                elif event.type == "failed":
                    outcome = "failed"
                yield event
        finally:
            self._record(request, started, int((time.monotonic() - began) * 1000), outcome, usage)

    async def submit_batch(self, request: ModelRequest, custom_id: str) -> str:
        return await self.inner.submit_batch(request, custom_id)

    async def batch_events(self, request: ModelRequest, batch_id: str, custom_id: str):
        """A batched call is traced once, when its result comes in."""
        events = await self.inner.batch_events(batch_id, custom_id)
        if events is not None:
            usage = next((e.payload for e in reversed(events) if e.type == "usage"), None)
            failed = any(e.type == "failed" for e in events)
            self._record(request, self.clock.now(), 0, "failed" if failed else "ok", usage)
        return events

    def _record(self, request, started, duration_ms: int, outcome: str, usage) -> None:
        who = request.attribution or {}
        if not who.get("owner_id"):
            return
        tokens = {"input": None, "output": None, "cache_read": None, "cache_write": None}
        # Only usage the provider reported counts. The demo model reports a free, empty part.
        parts = [
            p for p in usage_parts(usage) if p.reported and (p.input_tokens or p.output_tokens)
        ]
        if parts:
            tokens = {
                "input": sum(p.input_tokens or 0 for p in parts),
                "output": sum(p.output_tokens or 0 for p in parts),
                "cache_read": sum(p.cache_read_tokens or 0 for p in parts),
                "cache_write": sum(p.cache_write_tokens or 0 for p in parts),
            }
        sizes = request_sizes(request)
        with self.db.write() as conn:
            round_no = 0
            if who.get("turn_id"):
                round_no = conn.execute(
                    "SELECT COUNT(*) FROM model_calls WHERE turn_id = ?", (who["turn_id"],)
                ).fetchone()[0]
            conn.execute(
                "INSERT INTO model_calls (id, owner_id, workspace_id, turn_id, job_id, round,"
                " tier, role, policy, model, system_bytes, tools_bytes, messages_bytes,"
                " tool_count, message_count, outcome, input_tokens, output_tokens,"
                " cache_read_tokens, cache_write_tokens, charged_microusd, started_at,"
                " duration_ms) VALUES"
                " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex, who["owner_id"], who.get("workspace_id"),
                    who.get("turn_id"), who.get("job_id"), round_no, request.tier,
                    request.role, who.get("policy"), self.model, sizes["system_bytes"],
                    sizes["tools_bytes"], sizes["messages_bytes"], sizes["tool_count"],
                    sizes["message_count"], outcome, tokens["input"], tokens["output"],
                    tokens["cache_read"], tokens["cache_write"], charge_from_usage(usage),
                    stamp(started), duration_ms,
                ),
            )  # fmt: skip


def wrap_models(models: Mapping[str, ModelPort], db: Database, clock: Clock) -> dict:
    return {tier: Traced(model, db, clock) for tier, model in models.items()}


class Traces:
    def __init__(self, db: Database, clock: Clock, models: Mapping[str, ModelPort] | None = None):
        self.db = db
        self.clock = clock
        self.models = models or {}

    def report(self, ctx: OwnerContext, days: int = 7, recent: int = 30) -> dict:
        """Totals per role or policy over the last `days`, and the most recent turns and jobs."""
        since = stamp(self.clock.now() - timedelta(days=days))
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM model_calls WHERE owner_id = ? AND started_at >= ?"
                " ORDER BY started_at, rowid",
                (ctx.owner_id, since),
            ).fetchall()
        calls = [dict(row) for row in rows]
        groups: dict[str, list[dict]] = {}
        for call in calls:
            groups.setdefault(call["policy"] or call["role"], []).append(call)
        by_kind = [_summary(name, items) for name, items in sorted(groups.items())]
        units = _units(calls)
        return {
            "days": days,
            # Which model serves each tier, so the per-kind rows can be read against it.
            "models": {tier: model.model for tier, model in self.models.items()},
            "estimated": any(c["input_tokens"] is None for c in calls),
            "overall": _summary("all", calls) if calls else None,
            "turns": _unit_summary([u for u in units if u["kind"] == "turn"]),
            "by_kind": by_kind,
            "recent": list(reversed(units))[:recent],
        }


def _tokens(call: dict) -> dict:
    """Reported tokens, or an estimate from the request's size when none were reported."""
    if call["input_tokens"] is not None:
        return {
            "input": call["input_tokens"],
            "output": call["output_tokens"] or 0,
            "cache_read": call["cache_read_tokens"] or 0,
            "cache_write": call["cache_write_tokens"] or 0,
            "estimated": False,
        }
    size = call["system_bytes"] + call["tools_bytes"] + call["messages_bytes"]
    return {
        "input": size // BYTES_PER_TOKEN,
        "output": 0,
        "cache_read": 0,
        "cache_write": 0,
        "estimated": True,
    }


def _summary(name: str, calls: list[dict]) -> dict:
    tokens = [_tokens(c) for c in calls]
    prompt = sum(t["input"] + t["cache_read"] + t["cache_write"] for t in tokens)
    cache_read = sum(t["cache_read"] for t in tokens)
    charged = [c["charged_microusd"] for c in calls if c["charged_microusd"] is not None]
    return {
        "name": name,
        "calls": len(calls),
        "prompt_tokens": prompt,
        "output_tokens": sum(t["output"] for t in tokens),
        "cache_read_share": round(cache_read / prompt, 3) if prompt else 0.0,
        "mean_prompt_tokens": round(prompt / len(calls)) if calls else 0,
        "mean_tools_bytes": round(sum(c["tools_bytes"] for c in calls) / len(calls)),
        "charged_microusd": sum(charged) if charged else None,
        "median_ms": int(statistics.median(c["duration_ms"] for c in calls)) if calls else 0,
    }


def _units(calls: list[dict]) -> list[dict]:
    """Calls grouped into the turn or job they served, in order of their first call."""
    units: dict[str, dict] = {}
    for call in calls:
        key = call["turn_id"] or call["job_id"] or call["id"]
        unit = units.setdefault(
            key,
            {
                "kind": "turn" if call["turn_id"] else "job" if call["job_id"] else "call",
                "id": key,
                "role": call["role"],
                "policy": call["policy"],
                "started_at": call["started_at"],
                "calls": [],
            },
        )
        unit["calls"].append(call)
    out = []
    for unit in units.values():
        calls_ = unit.pop("calls")
        summary = _summary(unit["role"], calls_)
        out.append(
            {
                **unit,
                "rounds": len(calls_),
                "prompt_tokens": summary["prompt_tokens"],
                "output_tokens": summary["output_tokens"],
                "cache_read_share": summary["cache_read_share"],
                "charged_microusd": summary["charged_microusd"],
                "duration_ms": sum(c["duration_ms"] for c in calls_),
                "estimated": any(c["input_tokens"] is None for c in calls_),
            }
        )
    return out


def _unit_summary(units: list[dict]) -> dict | None:
    if not units:
        return None
    charged = [u["charged_microusd"] for u in units if u["charged_microusd"] is not None]
    return {
        "count": len(units),
        "mean_rounds": round(sum(u["rounds"] for u in units) / len(units), 2),
        "mean_prompt_tokens": round(sum(u["prompt_tokens"] for u in units) / len(units)),
        "median_ms": int(statistics.median(u["duration_ms"] for u in units)),
        "mean_charged_microusd": round(sum(charged) / len(charged)) if charged else None,
    }
