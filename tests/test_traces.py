"""Per-call traces (V4 task H1): every model call is recorded once, with request sizes,
reported tokens and timing, and summarised per role or policy."""

import asyncio

from fastapi.testclient import TestClient

from assistant.agent.contracts import ModelEvent, ModelMessage, ModelRequest, SystemBlock
from assistant.app import create_app
from assistant.config import Settings
from assistant.usage.traces import Traced, Traces
from model_fakes import DONE, PAID_MODEL, GatedModel, text

HEADERS = {"X-Assistant-Request": "1"}


def request(owner_id: str | None, **attribution) -> ModelRequest:
    who = {"owner_id": owner_id, **attribution} if owner_id else attribution
    return ModelRequest(
        system=[SystemBlock("You are a tutor.", "stable", cache=True)],
        messages=[ModelMessage.text("user", "What is a mutex?")],
        max_output_tokens=200,
        role="tutor",
        attribution=who,
    )


def cached_usage(read: int, write: int, fresh: int, out: int) -> ModelEvent:
    part = {
        "model": PAID_MODEL,
        "input_tokens": fresh,
        "cache_read_tokens": read,
        "cache_write_tokens": write,
        "output_tokens": out,
    }
    return ModelEvent("usage", {"parts": [part], "web_searches": 0, "final": True})


async def drain(model, req) -> None:
    async for _ in model.stream(req):
        pass


def test_each_call_is_traced_with_its_round_tokens_and_cache_share(db, clock, owner):
    inner = GatedModel(
        [text("A lock."), cached_usage(0, 900, 100, 50), DONE],
        [text("More."), cached_usage(900, 0, 120, 40), DONE],
        paid=True,
    )
    model = Traced(inner, db, clock)
    asyncio.run(drain(model, request(owner.owner_id, turn_id="t1", workspace_id="workspace-a")))
    asyncio.run(drain(model, request(owner.owner_id, turn_id="t1", workspace_id="workspace-a")))

    with db.read() as conn:
        rows = conn.execute("SELECT * FROM model_calls ORDER BY round").fetchall()
    assert [r["round"] for r in rows] == [0, 1]
    assert rows[1]["cache_read_tokens"] == 900 and rows[1]["outcome"] == "ok"
    assert rows[0]["system_bytes"] == len(b"You are a tutor.")
    assert rows[0]["charged_microusd"] is not None

    report = Traces(db, clock).report(owner)
    assert report["estimated"] is False
    tutor = report["by_kind"][0]
    assert tutor["name"] == "tutor" and tutor["calls"] == 2
    # 900 of the 2,020 prompt tokens were read from the cache.
    assert tutor["cache_read_share"] == round(900 / 2020, 3)
    (turn,) = report["recent"]
    assert turn["kind"] == "turn" and turn["rounds"] == 2
    assert report["turns"]["mean_rounds"] == 2


def test_a_call_without_an_owner_or_cut_short_is_recorded_honestly(db, clock, owner):
    model = Traced(GatedModel([text("Hi"), DONE], [text("Part")]), db, clock)
    asyncio.run(drain(model, request(None)))
    asyncio.run(drain(model, request(owner.owner_id, job_id="j1", policy="bookmark")))

    with db.read() as conn:
        rows = conn.execute("SELECT * FROM model_calls").fetchall()
    assert len(rows) == 1  # no owner, no trace
    assert rows[0]["outcome"] == "cancelled" and rows[0]["input_tokens"] is None
    report = Traces(db, clock).report(owner)
    assert report["estimated"] is True
    assert report["by_kind"][0]["name"] == "bookmark"
    assert report["recent"][0]["kind"] == "job"


def test_a_demo_turn_shows_up_in_the_usage_traces(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    services = app.state.services
    ctx = services.identity.local_context()
    workspace = services.workspaces.create(ctx, "Locks", "w1")["id"]
    thread = services.workspaces.create_thread(ctx, workspace, "Locks", "tutor", "t1")["id"]

    async def turn():
        started = services.conversations.start(ctx, thread, "What is a mutex?", "r1")
        await services.conversations._tasks[started["turn_id"]]

    asyncio.run(turn())
    with TestClient(app) as client:
        body = client.get("/api/v1/usage/traces", headers=HEADERS).json()
    (unit,) = body["recent"]
    assert unit["kind"] == "turn" and unit["role"] == "tutor" and unit["estimated"]
    assert body["by_kind"][0]["mean_tools_bytes"] > 0
