"""What model work has cost, per day and per model: the cost tracker behind the usage page.

It reads the per-call traces (usage/traces.py), so every call made through any provider
counts, at the charge worked out from the usage it reported. Free and local models show
their tokens at $0. A call whose usage or price is unknown is counted under
`unpriced_calls`, never as $0. Days are the owner's local dates.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database
from assistant.usage.pricing import format_usd

COLUMNS = (
    "day", "model", "tier", "calls", "failed_calls", "input_tokens", "output_tokens",
    "cache_read_tokens", "cache_write_tokens", "cost_usd", "unpriced_calls",
)  # fmt: skip


def cost_report(db: Database, clock: Clock, ctx: OwnerContext, days: int = 30) -> dict:
    since = clock.now() - timedelta(days=days)
    with db.read() as conn:
        tz = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
        rows = conn.execute(
            "SELECT model, tier, outcome, input_tokens, output_tokens, cache_read_tokens,"
            " cache_write_tokens, charged_microusd, started_at FROM model_calls"
            " WHERE owner_id = ? AND started_at >= ? ORDER BY started_at",
            (ctx.owner_id, stamp(since)),
        ).fetchall()
    zone = ZoneInfo(tz[0] if tz else "UTC")
    groups: dict[tuple[str, str, str], dict] = {}
    for row in rows:
        day = datetime.fromisoformat(row["started_at"]).astimezone(zone).date().isoformat()
        group = groups.setdefault(
            (day, row["model"], row["tier"]),
            {
                "calls": 0, "failed_calls": 0, "input_tokens": 0, "output_tokens": 0,
                "cache_read_tokens": 0, "cache_write_tokens": 0, "microusd": 0,
                "unpriced_calls": 0,
            },
        )  # fmt: skip
        group["calls"] += 1
        group["failed_calls"] += row["outcome"] != "ok"
        for key in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"):
            group[key] += row[key] or 0
        if row["charged_microusd"] is None:
            group["unpriced_calls"] += row["input_tokens"] is not None
        else:
            group["microusd"] += row["charged_microusd"]
    lines = [
        {
            "day": day,
            "model": model,
            "tier": tier,
            **{k: v for k, v in g.items() if k != "microusd"},
            "cost_usd": format_usd(g["microusd"]),
        }  # fmt: skip
        for (day, model, tier), g in sorted(groups.items(), reverse=True)
    ]
    by_model: dict[str, dict] = {}
    for line, ((_, model, _), g) in zip(lines, sorted(groups.items(), reverse=True), strict=True):
        total = by_model.setdefault(model, {"model": model, "calls": 0, "microusd": 0})
        total["calls"] += line["calls"]
        total["microusd"] += g["microusd"]
    return {
        "days": days,
        "total_usd": format_usd(sum(g["microusd"] for g in groups.values())),
        "by_model": [
            {"model": t["model"], "calls": t["calls"], "cost_usd": format_usd(t["microusd"])}
            for t in sorted(by_model.values(), key=lambda t: -t["microusd"])
        ],
        "lines": lines,
    }


def as_csv(report: dict) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS)
    writer.writeheader()
    for line in report["lines"]:
        writer.writerow({k: line[k] for k in COLUMNS})
    return out.getvalue()
