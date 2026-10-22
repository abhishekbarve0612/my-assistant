import asyncio
import contextlib

from assistant.usage.service import BudgetService, StudySessions
from model_fakes import (
    DONE,
    GatedModel,
    collect,
    finished,
    make_service,
    make_thread,
    set_budget,
    text,
    until_seq,
    usage,
)


async def test_restart_closes_the_turn_and_reconnect_never_calls_the_model(db, clock, owner):
    set_budget(db, clock, owner)
    never = asyncio.Event()
    model = GatedModel(
        [usage(output_tokens=None, final=False), text("Hel"), text("lo"), never], paid=True
    )
    before = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = before.start(owner, thread, "hi", "r1")["turn_id"]
    await until_seq(before, owner, turn_id, 3)

    # The process dies: a new service on the same database takes over.
    after_model = GatedModel(paid=True)
    after = make_service(db, clock, after_model)
    assert after.recover_interrupted() == 1

    resumed = await collect(after, owner, turn_id, after=3)
    assert [(e["seq"], e["type"]) for e in resumed] == [(4, "error")]
    payload = resumed[0]["payload"]
    assert payload["code"] == "interrupted" and payload["retryable"] is True
    assert payload["text"] == "Hello"
    assert payload["cost"] == {"status": "unknown", "microusd": None}
    assert model.dispatches == 1 and after_model.dispatches == 0
    items = after.messages(owner, thread)["items"]
    assert (items[-1]["text"], items[-1]["state"]) == ("Hello", "partial")
    # Unknown usage keeps the whole reservation charged.
    with db.read() as conn:
        reservation = conn.execute("SELECT * FROM budget_reservations").fetchone()
    assert reservation["state"] == "missing"
    assert reservation["charged_microusd"] == reservation["held_microusd"]
    # A second recovery finds nothing to do.
    assert after.recover_interrupted() == 0

    # The old task waking up later cannot add to the closed turn.
    never.set()
    with contextlib.suppress(Exception):
        await asyncio.wait_for(finished(before, turn_id), 2)
    assert len(await collect(after, owner, turn_id)) == 4


async def test_recovery_releases_a_reservation_that_was_never_dispatched(db, clock, owner):
    set_budget(db, clock, owner)
    session = StudySessions(db, clock).current(owner)
    budgets = BudgetService(db, clock)
    budgets.reserve(owner, session, 5_000, request_id="turn:lost:0")
    service = make_service(db, clock, GatedModel())
    service.recover_interrupted()
    assert budgets.day_summary(owner)["committed_microusd"] == 0


async def test_recovery_settles_a_call_left_open_after_a_stop(db, clock, owner):
    set_budget(db, clock, owner)
    gate = asyncio.Event()
    model = GatedModel(
        [usage(100, None, final=False), text("a"), gate, usage(100, 5), DONE], paid=True
    )
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hi", "r1")["turn_id"]
    await until_seq(service, owner, turn_id, 2)
    service.stop(owner, turn_id, "s1")
    # The process dies during the stop grace period, before the call is settled.
    service._tasks[turn_id].cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await service._tasks[turn_id]

    make_service(db, clock, GatedModel()).recover_interrupted()
    with db.read() as conn:
        call = conn.execute("SELECT state FROM turn_calls").fetchone()
        reservation = conn.execute("SELECT state FROM budget_reservations").fetchone()
    assert call["state"] == "settled"
    assert reservation["state"] == "missing"
    events = await collect(service, owner, turn_id)
    assert [e["type"] for e in events] == ["accepted", "text_delta", "stopped"]


def test_app_restart_recovers_and_serves_stored_events(tmp_path):
    import time

    from fastapi.testclient import TestClient

    from assistant.app import create_app
    from assistant.config import Settings

    settings = Settings(data_dir=tmp_path, allowed_hosts=["testserver"])
    headers = {"X-Assistant-Request": "1"}
    app = create_app(settings)
    gate = asyncio.Event()
    app.state.services.conversations.models["conversation"] = GatedModel([text("Part"), gate])
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "W", "request_id": "w"}, headers=headers
        ).json()
        thread = client.post(
            f"/api/v1/workspaces/{workspace['id']}/threads",
            json={"title": "T", "request_id": "t"},
            headers=headers,
        ).json()
        turn = client.post(
            f"/api/v1/threads/{thread['id']}/turns",
            json={"text": "hi", "request_id": "r"},
            headers=headers,
        ).json()
        for _ in range(200):
            if client.get(f"/api/v1/turns/{turn['turn_id']}").json()["last_seq"] >= 2:
                break
            time.sleep(0.01)

    restarted = create_app(settings)
    with TestClient(restarted) as client:
        body = client.get(f"/api/v1/turns/{turn['turn_id']}/events", params={"after_seq": 2}).text
        assert "event: error" in body and '"code":"interrupted"' in body
        messages = client.get(f"/api/v1/threads/{thread['id']}/messages").json()
        assert messages["items"][-1]["text"] == "Part"
        assert messages["running_turn"] is None
