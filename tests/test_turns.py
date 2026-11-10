import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from assistant.agent.contracts import ModelEvent, ModelMessage, ModelRequest, SystemBlock
from assistant.agent.costs import charge_from_usage, input_token_bound
from assistant.agent.providers.demo import DemoModel
from assistant.agent.providers.legacy import LegacyModel, to_speaker_request
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from chatty.pricing import UsagePart
from chatty.providers.anthropic_provider import AnthropicProvider
from chatty.providers.base import ProviderError, ProviderEvent
from model_fakes import (
    DONE,
    PAID_MODEL,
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

HEADERS = {"X-Assistant-Request": "1"}


async def test_history_preserves_the_stored_reply_limit_and_message_positions(db, clock, owner):
    service = make_service(db, clock, DemoModel())
    thread = make_thread(db, clock, owner, "workspace-a")
    turn = service.start(owner, thread, "Explain a lock", "history-limit")
    await finished(service, turn["turn_id"])
    # A completed event is the durable source of an early-stop reason.
    with db.write() as conn:
        conn.execute(
            "UPDATE turn_events SET payload_json = json_set(payload_json, '$.limited_by', 'length')"
            " WHERE turn_id = ? AND type = 'completed'",
            (turn["turn_id"],),
        )
    messages = service.messages(owner, thread)["items"]
    assert messages[-1].get("limited_by") == "length"
    assert [item.get("ordinal") for item in messages] == [1, 2]
    assert messages[0].get("limited_by") is None


async def test_turns_keep_the_cached_prefix_byte_identical(db, clock, owner):
    bookmarks = iter(["Next: try a lock-free queue.", "Next: compare with a mutex."])
    model = DemoModel()
    service = make_service(
        db, clock, model, context_layers=lambda *_: ("About me: backend engineer.", next(bookmarks))
    )
    thread = make_thread(db, clock, owner, "workspace-a")

    first = service.start(owner, thread, "What is a spinlock?", "r1")
    await finished(service, first["turn_id"])
    clock.advance(minutes=3)
    second = service.start(owner, thread, "And a mutex?", "r2")
    await finished(service, second["turn_id"])

    one, two = model.requests
    layout = [(b.layer, b.cache) for b in one.ordered_system()]
    assert layout == [
        ("stable", False),
        ("stable", True),
        ("slow", True),
        ("volatile", False),
        ("volatile", False),
    ]
    assert [(b.layer, b.cache) for b in two.ordered_system()] == layout
    for layer in ("stable", "slow"):
        assert one.system_text(layer).encode() == two.system_text(layer).encode()
    assert one.system_text("volatile") != two.system_text("volatile")
    # The conversation prefix only grows.
    assert two.messages[: len(one.messages)] == one.messages
    assert [m.role for m in two.messages] == ["user", "assistant", "user"]

    # The Anthropic request builder puts cache points after the stable and slow layers
    # and keeps the volatile layer after the last breakpoint.
    provider = AnthropicProvider("claude-sonnet-5-5", client=SimpleNamespace())
    params = [provider._speaker_params(to_speaker_request(r)) for r in (one, two)]
    for p in params:
        assert [b.get("cache_control") for b in p["system"]] == [{"type": "ephemeral"}] * 2
        assert p["messages"][-1]["role"] == "system"
        assert (
            "lock-free" in p["messages"][-1]["content"] or "mutex" in p["messages"][-1]["content"]
        )
    assert params[0]["system"] == params[1]["system"]


async def test_duplicate_start_returns_the_same_turn(db, clock, owner):
    model = GatedModel()
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    first = service.start(owner, thread, "hello", "r1")
    again = service.start(owner, thread, "hello", "r1")
    assert again["turn_id"] == first["turn_id"]
    assert again["user_message"] == first["user_message"]
    await finished(service, first["turn_id"])
    assert model.dispatches == 1
    with pytest.raises(DomainError) as err:
        service.start(owner, thread, "something else", "r1")
    assert err.value.code == "request_id_conflict"
    assert len(service.messages(owner, thread)["items"]) == 2


async def test_only_one_running_turn_per_thread(db, clock, owner):
    gate = asyncio.Event()
    service = make_service(db, clock, GatedModel([text("a"), gate, DONE]))
    thread = make_thread(db, clock, owner, "workspace-a")
    other = make_thread(db, clock, owner, "workspace-a", "t2")
    first = service.start(owner, thread, "one", "r1")
    with pytest.raises(DomainError) as err:
        service.start(owner, thread, "two", "r2")
    assert err.value.code == "conflict"
    assert service.messages(owner, thread)["running_turn"]["turn_id"] == first["turn_id"]
    # Another thread is independent.
    elsewhere = service.start(owner, other, "three", "r3")
    gate.set()
    await finished(service, first["turn_id"])
    await finished(service, elsewhere["turn_id"])
    assert service.messages(owner, thread)["running_turn"] is None
    # Once the first finishes the thread takes a new turn.
    later = service.start(owner, thread, "two", "r4")
    await finished(service, later["turn_id"])


async def test_resume_after_disconnect_reads_stored_events_without_a_new_call(db, clock, owner):
    gate = asyncio.Event()
    model = GatedModel([text("Hel"), text("lo"), gate, text("!"), DONE])
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hi", "r1")["turn_id"]

    seen = []
    stream = service.events(owner, turn_id, 0)
    async for event in stream:
        seen.append(event["seq"])
        if event["seq"] == 3:
            break  # the client drops the connection
    await stream.aclose()
    assert seen == [1, 2, 3]

    gate.set()
    await finished(service, turn_id)
    resumed = await collect(service, owner, turn_id, after=3)
    resumed_sequences = [e["seq"] for e in resumed]
    assert resumed_sequences == [4, 5]
    assert [e["type"] for e in resumed] == ["text_delta", "completed"]
    assert resumed[-1]["payload"]["text"] == "Hello!"
    assert model.dispatches == 1
    # Reading again after the end returns nothing and still calls nothing.
    assert await collect(service, owner, turn_id, after=5) == []
    assert model.dispatches == 1
    items = service.messages(owner, thread)["items"]
    assert [(m["role"], m["text"], m["state"]) for m in items] == [
        ("user", "hi", "complete"),
        ("assistant", "Hello!", "complete"),
    ]
    assert items[1]["answered_as"] == "tutor"


async def test_live_reader_sees_every_event_in_order(db, clock, owner):
    gate = asyncio.Event()
    service = make_service(db, clock, GatedModel([text("a"), gate, text("b"), DONE]))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hi", "r1")["turn_id"]
    reader = asyncio.create_task(collect(service, owner, turn_id))
    await until_seq(service, owner, turn_id, 2)
    gate.set()
    events = await asyncio.wait_for(reader, 5)
    assert [e["seq"] for e in events] == [1, 2, 3, 4]
    assert [e["type"] for e in events] == ["accepted", "text_delta", "text_delta", "completed"]


async def test_stop_keeps_partial_text_ignores_late_text_and_records_late_usage(db, clock, owner):
    set_budget(db, clock, owner)
    gate = asyncio.Event()
    model = GatedModel(
        [
            usage(output_tokens=None, final=False),
            text("Hel"),
            gate,
            text("lo"),
            usage(100, 30),
            DONE,
        ],
        paid=True,
    )
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hi", "r1")["turn_id"]
    await until_seq(service, owner, turn_id, 2)

    result = service.stop(owner, turn_id, "s1")
    assert result == {"ok": True, "turn_id": turn_id, "state": "stopped"}
    assert service.stop(owner, turn_id, "s1") == result  # a retried stop is the same stop
    # The model keeps talking after the runner has seen the stop.
    asyncio.get_running_loop().call_later(0.2, gate.set)
    await finished(service, turn_id)

    events = await collect(service, owner, turn_id)
    assert [e["type"] for e in events] == ["accepted", "text_delta", "stopped"]
    assert events[-1]["payload"]["text"] == "Hel"
    items = service.messages(owner, thread)["items"]
    assert (items[-1]["text"], items[-1]["state"]) == ("Hel", "partial")
    # Late usage is still recorded and charged at its real price.
    with db.read() as conn:
        call = conn.execute("SELECT * FROM turn_calls WHERE turn_id = ?", (turn_id,)).fetchone()
        reservation = conn.execute(
            "SELECT * FROM budget_reservations WHERE id = ?", (call["reservation_id"],)
        ).fetchone()
    assert call["state"] == "settled"
    expected = charge_from_usage(usage(100, 30).payload)
    assert reservation["state"] == "observed"
    assert reservation["charged_microusd"] == expected == call["charged_microusd"]
    # A stop after the end changes nothing.
    assert service.stop(owner, turn_id, "s2")["state"] == "stopped"
    assert len(await collect(service, owner, turn_id)) == 3


async def test_stop_while_waiting_on_the_model_ends_promptly(db, clock, owner, monkeypatch):
    monkeypatch.setattr("assistant.conversations.service.STOP_GRACE_SECONDS", 0.05)
    set_budget(db, clock, owner)
    never = asyncio.Event()
    model = GatedModel([usage(output_tokens=None, final=False), text("Hm"), never], paid=True)
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hi", "r1")["turn_id"]
    await until_seq(service, owner, turn_id, 2)
    service.stop(owner, turn_id, "s1")
    await asyncio.wait_for(finished(service, turn_id), 2)
    with db.read() as conn:
        reservation = conn.execute(
            "SELECT state, charged_microusd, held_microusd FROM budget_reservations"
        ).fetchone()
    # The output size is unknown, so the whole hold stays charged.
    assert reservation["state"] == "missing"
    assert reservation["charged_microusd"] == reservation["held_microusd"] > 0


async def test_paid_turn_reserves_before_dispatch_and_reconciles(db, clock, owner):
    set_budget(db, clock, owner)
    model = GatedModel([text("Hi"), usage(200, 10), DONE], paid=True)
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hello", "r1")["turn_id"]
    await finished(service, turn_id)
    events = await collect(service, owner, turn_id)
    cost = events[-1]["payload"]["cost"]
    expected = charge_from_usage(usage(200, 10).payload)
    assert cost == {"status": "exact", "microusd": expected}
    with db.read() as conn:
        reservation = conn.execute("SELECT * FROM budget_reservations").fetchone()
        session = conn.execute("SELECT id FROM study_sessions").fetchone()
    assert reservation["state"] == "observed"
    assert reservation["study_session_id"] == session["id"]
    assert reservation["request_id"] == f"turn:{turn_id}:0"
    assert reservation["held_microusd"] >= expected


async def test_paid_turn_without_a_budget_never_dispatches(db, clock, owner):
    model = GatedModel(paid=True)
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hello", "r1")["turn_id"]
    await finished(service, turn_id)
    events = await collect(service, owner, turn_id)
    assert events[-1]["type"] == "error"
    assert events[-1]["payload"]["code"] == "budget_not_configured"
    assert model.dispatches == 0
    # The owner's message is kept; the thread can take the next turn.
    assert [m["role"] for m in service.messages(owner, thread)["items"]] == ["user", "assistant"]
    assert service.messages(owner, thread)["items"][-1]["error"]["code"] == "budget_not_configured"


async def test_budget_exhaustion_blocks_dispatch(db, clock, owner):
    set_budget(db, clock, owner, usd_micro=10)
    model = GatedModel(paid=True)
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hello", "r1")["turn_id"]
    await finished(service, turn_id)
    events = await collect(service, owner, turn_id)
    assert events[-1]["payload"]["code"] == "budget_exceeded"
    assert model.dispatches == 0


async def test_model_failure_is_a_terminal_error_with_partial_text(db, clock, owner):
    failure = ModelEvent("failed", {"code": "rate_limited", "message": "Busy.", "retryable": True})
    service = make_service(db, clock, GatedModel([text("Part"), failure]))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hello", "r1")["turn_id"]
    await finished(service, turn_id)
    last = (await collect(service, owner, turn_id))[-1]
    assert last["type"] == "error"
    assert last["payload"]["code"] == "rate_limited"
    assert last["payload"]["retryable"] is True
    assert last["payload"]["text"] == "Part"
    assert service.get_turn(owner, turn_id)["state"] == "failed"


async def test_another_owner_cannot_see_or_stop_a_turn(db, clock, owner, other_owner):
    service = make_service(db, clock, GatedModel())
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hello", "r1")["turn_id"]
    await finished(service, turn_id)
    for call in (
        lambda: service.events(other_owner, turn_id, 0),
        lambda: service.stop(other_owner, turn_id, "x"),
        lambda: service.messages(other_owner, thread),
        lambda: service.start(other_owner, thread, "hi", "x2"),
    ):
        with pytest.raises(DomainError) as err:
            call()
        assert err.value.code == "not_found"


async def test_role_can_change_per_turn(db, clock, owner):
    model = DemoModel()
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    turn = service.start(owner, thread, "plan my week", "r1", role="coach")
    await finished(service, turn["turn_id"])
    assert "Role: Coach" in model.requests[0].system_text("stable")
    assert service.messages(owner, thread)["items"][-1]["answered_as"] == "coach"
    with pytest.raises(DomainError):
        service.start(owner, thread, "x", "r2", role="pirate")


def test_input_bound_is_at_least_the_prompt_bytes():
    request = ModelRequest(
        system=[SystemBlock("ナ" * 100, "stable")],
        messages=[ModelMessage.text("user", "🙂" * 50)],
        max_output_tokens=10,
    )
    assert input_token_bound(request) >= 300 + 200


class FakeChattyProvider:
    name = "anthropic"
    model = PAID_MODEL

    def __init__(self, events=None, error=None):
        self.events = events or []
        self.error = error
        self.requests = []

    async def stream(self, request):
        self.requests.append(request)
        for event in self.events:
            yield event
        if self.error:
            raise self.error


async def test_legacy_wrapper_maps_events_and_refuses_tools():
    part = UsagePart(model=PAID_MODEL, input_tokens=10, output_tokens=5)
    provider = FakeChattyProvider(
        [
            ProviderEvent("usage", usage=(part,)),
            ProviderEvent("text", "hi"),
            ProviderEvent("done", usage=(part,)),
        ]
    )
    model = LegacyModel(provider)
    assert model.capabilities.native_tools is False and model.capabilities.paid
    request = ModelRequest(
        system=[SystemBlock("v", "volatile"), SystemBlock("s", "stable", True)],
        messages=[ModelMessage.text("user", "a"), ModelMessage.text("user", "b")],
        max_output_tokens=50,
    )
    out = [e async for e in model.stream(request)]
    assert [e.type for e in out] == ["usage", "text_delta", "usage", "completed"]
    assert out[2].payload["final"] is True
    speaker = provider.requests[0]
    assert (speaker.stable_system, speaker.volatile_system) == ("s", "v")
    assert [m.content for m in speaker.messages] == ["a\n\nb"]

    from assistant.agent.contracts import ToolDefinition

    with_tools = ModelRequest(
        system=[],
        messages=request.messages,
        max_output_tokens=50,
        tools=[ToolDefinition("search", "Search sources.", {"type": "object"})],
    )
    refused = [e async for e in model.stream(with_tools)]
    assert [e.type for e in refused] == ["failed"]
    assert refused[0].payload["code"] == "tools_unsupported"
    assert len(provider.requests) == 1

    failing = LegacyModel(
        FakeChattyProvider(error=ProviderError("rate_limited", "Busy", retryable=True))
    )
    failed = [e async for e in failing.stream(request)]
    assert failed[-1].payload == {
        "code": "rate_limited",
        "message": "Busy",
        "retryable": True,
        "not_dispatched": True,
    }


def _frames(body: str) -> list[dict]:
    return [
        json.loads(line[5:])
        for line in body.replace("\r\n", "\n").split("\n")
        if line.startswith("data:")
    ]


def test_turn_routes_in_demo_mode(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        ).json()
        thread = client.post(
            f"/api/v1/workspaces/{workspace['id']}/threads",
            json={"title": "Locks", "request_id": "t1"},
            headers=HEADERS,
        ).json()
        body = {"text": "What is a lock?", "request_id": "turn-1"}
        missing_header = client.post(f"/api/v1/threads/{thread['id']}/turns", json=body)
        assert missing_header.status_code == 403
        started = client.post(f"/api/v1/threads/{thread['id']}/turns", json=body, headers=HEADERS)
        assert started.status_code == 201
        turn = started.json()
        assert turn["state"] == "running"
        assert turn["user_message"]["text"] == "What is a lock?"

        with client.stream("GET", f"/api/v1/turns/{turn['turn_id']}/events") as response:
            assert response.headers["content-type"].startswith("text/event-stream")
            raw = "".join(response.iter_text())
        frames = _frames(raw)
        assert frames[0] == {
            "turn_id": turn["turn_id"],
            "seq": 1,
            "type": "accepted",
            "payload": {},
        }
        assert frames[-1]["type"] == "completed"
        assert frames[-1]["payload"]["cost"] == {"status": "demo", "microusd": 0}
        assert "Demo mode" in frames[-1]["payload"]["text"]
        assert [f["seq"] for f in frames] == list(range(1, len(frames) + 1))
        assert "id: 1\nevent: accepted\n" in raw

        resumed = client.get(
            f"/api/v1/turns/{turn['turn_id']}/events", params={"after_seq": len(frames) - 1}
        )
        assert [f["type"] for f in _frames(resumed.text)] == ["completed"]

        again = client.post(f"/api/v1/threads/{thread['id']}/turns", json=body, headers=HEADERS)
        assert again.status_code == 201
        assert again.json()["turn_id"] == turn["turn_id"]
        assert again.json()["state"] == "completed"

        messages = client.get(f"/api/v1/threads/{thread['id']}/messages").json()
        assert [m["role"] for m in messages["items"]] == ["user", "assistant"]
        assert messages["running_turn"] is None

        stopped = client.post(
            f"/api/v1/turns/{turn['turn_id']}/stop", json={"request_id": "s1"}, headers=HEADERS
        )
        assert stopped.json() == {"ok": True, "turn_id": turn["turn_id"], "state": "completed"}
        assert client.get("/api/v1/turns/nope/events").status_code == 404
        assert (
            client.post(
                f"/api/v1/threads/{thread['id']}/turns",
                json={"text": " ", "request_id": "x"},
                headers=HEADERS,
            ).status_code
            == 422
        )


async def test_turn_start_hook_names_the_workspace_once(db, clock, owner):
    seen = []
    service = make_service(
        db, clock, GatedModel(), on_turn_start=lambda ctx, ws: seen.append((ctx.owner_id, ws))
    )
    thread = make_thread(db, clock, owner, "workspace-a")
    turn = service.start(owner, thread, "hi", "r1")
    service.start(owner, thread, "hi", "r1")  # a replay is not a new turn
    await finished(service, turn["turn_id"])
    assert seen == [("owner-a", "workspace-a")]


async def test_streamed_text_is_stored_in_batches_but_arrives_whole_and_in_order(db, clock, owner):
    pieces = [f"w{i} " for i in range(60)]
    service = make_service(db, clock, GatedModel([*[text(p) for p in pieces], DONE]))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hi", "r1")["turn_id"]
    await finished(service, turn_id)
    events = await collect(service, owner, turn_id)
    deltas = [e["payload"]["text"] for e in events if e["type"] == "text_delta"]
    assert "".join(deltas) == "".join(pieces)
    assert len(deltas) < 10  # not one write per model token
    assert events[-1]["type"] == "completed"
    assert service.messages(owner, thread)["items"][-1]["text"] == "".join(pieces)


async def test_held_text_is_stored_after_a_pause_without_waiting_for_the_next_event(
    db, clock, owner
):
    from assistant.conversations import events as stored

    def streamed() -> str:
        with db.read() as conn:
            rows = stored.read_after(conn, owner.owner_id, turn_id, 0)
        return "".join(e["payload"]["text"] for e in rows if e["type"] == "text_delta")

    gate = asyncio.Event()
    service = make_service(
        db, clock, GatedModel([text("a"), text("b"), text("c"), gate, text("d"), DONE])
    )
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hi", "r1")["turn_id"]
    await asyncio.sleep(0.3)  # the model is paused: a timer stores what was held back
    assert streamed() == "abc"
    gate.set()
    await finished(service, turn_id)
    assert streamed() == "abcd"
