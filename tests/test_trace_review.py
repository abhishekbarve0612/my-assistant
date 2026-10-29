"""Trace review (whole-app plan, phase 0): recent turns laid out with fixed-rule flags."""

from __future__ import annotations

import json

from assistant.agent.providers.demo import DemoModel
from assistant.usage.review import flags, review
from model_fakes import finished, make_service, make_thread


async def test_recent_turns_are_listed_newest_first_with_flags(db, clock, owner):
    service = make_service(db, clock, DemoModel())
    thread = make_thread(db, clock, owner, "workspace-a")
    first = service.start(owner, thread, "Explain a lock", "r1")
    await finished(service, first["turn_id"])
    clock.advance(minutes=5)
    second = service.start(owner, thread, "And a semaphore?", "r2")
    await finished(service, second["turn_id"])
    with db.write() as conn:
        conn.execute(
            "INSERT INTO turn_events (turn_id, seq, owner_id, type, payload_json, created_at)"
            " VALUES (?, 99, ?, 'tool_activity', ?, ?)",
            (second["turn_id"], owner.owner_id,
             json.dumps({"call_id": "c1", "name": "search_sources", "summary": "", "state":
                         "failed"}), clock.now().isoformat()),
        )  # fmt: skip
    with db.read() as conn:
        text = review(conn, owner.owner_id, clock.now())
    assert text.startswith("# Trace review")
    assert "The last 2 chat turns" in text and "1 has a flag" in text
    assert text.index("And a semaphore?") < text.index("Explain a lock")
    assert "- Flags: tool failed: search_sources" in text
    assert text.count("- Mark: ") == 2

    clock.advance(days=15)
    with db.read() as conn:
        assert "No chat turns yet" in review(conn, owner.owner_id, clock.now())


def test_flags_follow_fixed_rules():
    turn = {"state": "completed", "tools": [{"name": "model_fallback", "state": "done"}],
            "limited_by": "length", "seconds": 31.0, "rounds": 5, "answer": "x" * 3000}  # fmt: skip
    assert flags(turn) == [
        "fell back to another model", "cut off by length", "slow (31s)", "5 model rounds",
        "long reply (3000 characters)",
    ]  # fmt: skip
