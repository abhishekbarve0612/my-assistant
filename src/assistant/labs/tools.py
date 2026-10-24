"""run_lab: the assistant runs a scenario lab instead of estimating the numbers itself."""

from __future__ import annotations

from assistant.labs.catalog import LABS, table
from assistant.labs.service import compute


def lab_tools() -> list:
    from assistant.agent.tools import Tool, ToolCall

    def run_lab(call: ToolCall, arguments: dict) -> dict:
        found = LABS[arguments["lab"]]
        values, result = compute(found, arguments.get("params"))
        return {
            "lab": found.id,
            "table": table(found, values, result),
            "assumptions": found.assumptions,
            "note": "Computed exactly from these settings. The owner can open this lab in the"
            " app's Labs page to change the settings and predict before running.",
        }

    catalog = "; ".join(
        f"{lab.id} ({', '.join(f'{p.key} {p.minimum:g}-{p.maximum:g}' for p in lab.params)})"
        for lab in LABS.values()
    )
    return [
        Tool(
            name="run_lab",
            description=(
                "Compute a what-if exactly instead of estimating it: queueing for a server pool,"
                " a cache's latency and database load, quorum replication, Kafka partitions and"
                " consumers, Java HashMap resizing, a token-bucket rate limiter, consistent"
                " hashing, LRU/LFU/FIFO eviction, B+tree index depth, retry storms. Settings left"
                f" out use defaults. Labs and settings: {catalog}."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "lab": {"type": "string", "enum": sorted(LABS)},
                    "params": {
                        "type": "object",
                        "additionalProperties": {"type": "number"},
                    },
                },
                "required": ["lab"],
                "additionalProperties": False,
            },
            handler=run_lab,
            summary=lambda a: f"Ran the {a.get('lab', '')} lab",
        )
    ]
