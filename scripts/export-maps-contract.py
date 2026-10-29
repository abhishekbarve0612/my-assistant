"""Record the learning map, Learn mode and today's session API from a real run, for the web
app's fake server (web/src/api/__fixtures__/maps-contract.json).

Run from the project: uv run python scripts/export-maps-contract.py
"""

import asyncio
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.sources.models import SourceInput

H = {"X-Assistant-Request": "1"}
OUT = Path(__file__).resolve().parents[1] / "web/src/api/__fixtures__/maps-contract.json"


def record() -> str:
    clock = FrozenClock(datetime(2026, 10, 29, 4, 0, tzinfo=UTC))
    app = create_app(
        Settings(data_dir=Path(tempfile.mkdtemp()), allowed_hosts=["testserver"]), clock=clock
    )
    s = app.state.services
    ctx = s.identity.local_context()
    c = TestClient(app)
    ws = s.workspaces.create(ctx, "System design", "w1")["id"]
    seeds = c.get("/api/v1/maps/seeds", headers=H).json()
    made = c.post(
        "/api/v1/maps/seed", json={"workspace_id": ws, "seed": "hld", "request_id": "x1"}, headers=H
    ).json()
    m = c.post(f"/api/v1/maps/{made['id']}/accept", json={"request_id": "x2"}, headers=H).json()
    ids = {n["key"]: n["id"] for n in m["nodes"]}
    for k, st in (
        ("requirements", "solid"),
        ("client-server", "solid"),
        ("api-design", "skip"),
        ("databases", "solid"),
    ):
        c.post(
            f"/api/v1/map-nodes/{ids[k]}/status",
            json={"status": st, "request_id": "s" + k},
            headers=H,
        )
    src = s.sources.ingest(
        ctx,
        ws,
        SourceInput("markdown", "db.md", b"# Indexes\n\nA b-tree index keeps keys sorted."),
        "src1",
    )
    items = s.recall.propose(
        ctx,
        ws,
        [
            {"question": q, "answer_hint": ""}
            for q in [
                "Why does an index make lookups faster?",
                "What does stateless mean for http servers?",
            ]
        ],
        {"kind": "source", "id": src.source_id, "revision": src.revision},
        "p1",
    )
    for i, it in enumerate(items):
        s.recall.accept(ctx, it.id, f"k{i}")
    clock.advance(days=3)
    m = c.get(f"/api/v1/maps/{made['id']}", headers=H).json()
    node = c.get(f"/api/v1/map-nodes/{ids['indexing']}", headers=H).json()
    session = c.get(f"/api/v1/today/session?workspace_id={ws}", headers=H).json()
    learn = c.post(
        f"/api/v1/map-nodes/{ids['indexing']}/learn", json={"request_id": "l1"}, headers=H
    ).json()
    listed = c.get(f"/api/v1/maps?workspace_id={ws}", headers=H).json()

    # A topic broken down from the headings of his sources (no model), then a typed link.
    s.sources.ingest(
        ctx,
        ws,
        SourceInput(
            "markdown",
            "kafka.md",
            b"# Kafka partitions\n\nA topic is split into partitions.\n\n"
            b"# Kafka consumer groups\n\nEach partition goes to one consumer in a group.\n",
        ),
        "src2",
    )
    started = c.post(
        f"/api/v1/map-nodes/{ids['queues']}/breakdown",
        json={"instruction": "", "request_id": "d1"},
        headers=H,
    ).json()

    async def drain():
        while await run_once(s.jobs, HANDLERS, "export"):
            pass

    asyncio.run(drain())
    breakdown = c.get(f"/api/v1/map-breakdowns/{started['id']}", headers=H).json()
    c.post(f"/api/v1/map-breakdowns/{started['id']}/accept", json={"request_id": "d2"}, headers=H)
    nested = c.get(f"/api/v1/maps/{made['id']}", headers=H).json()
    child = next(n for n in nested["nodes"] if n["key"] == "kafka-consumer-groups")
    nested_node = c.get(f"/api/v1/map-nodes/{child['id']}", headers=H).json()
    note = s.library.apply(
        ctx,
        ws,
        {
            "type": "create_note",
            "kind": "my_note",
            "title": "Queue notes",
            "markdown": "# Queues\nSee [[Caching]] and [[Kafka consumer groups]], and"
            " [[Backpressure]]. Indexes help reads.",
        },
        s.library.tree(ctx, ws)["revision"],
        "n1",
    )
    graph = c.get(f"/api/v1/workspaces/{ws}/graph", headers=H).json()
    note_links = c.get(f"/api/v1/notes/{note.id}/links", headers=H).json()
    estimate = c.get(f"/api/v1/map-nodes/{child['id']}/notes/estimate", headers=H).json()
    out = {
        "seeds": seeds,
        "list": listed,
        "map": m,
        "node": node,
        "today_session": session,
        "learn": learn,
        "breakdown": breakdown,
        "nested_map": nested,
        "nested_node": nested_node,
        "graph": graph,
        "note_links": note_links,
        "topic_estimate": estimate,
    }
    text = json.dumps(out, indent=1, sort_keys=True)
    for real, fake in ((ws, "w1"),):
        text = text.replace(real, fake)
    return text + "\n"


if __name__ == "__main__":
    OUT.write_text(record())
    sys.exit(0)
