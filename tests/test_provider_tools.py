import json

import anthropic
import httpx2

from assistant.agent.contracts import ModelMessage, ModelRequest, SystemBlock, ToolDefinition
from assistant.agent.providers.anthropic import AnthropicModel

TOOL = ToolDefinition(
    "lookup",
    "Look something up.",
    {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
)


def sse(*events: dict) -> str:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def message_stream(blocks: list[dict], stop_reason: str = "end_turn", usage: dict | None = None):
    start = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 120, "output_tokens": 1, "cache_read_input_tokens": 100},
    }
    events: list[dict] = [{"type": "message_start", "message": start}]
    for index, block in enumerate(blocks):
        if block["type"] == "text":
            events.append(
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {"type": "text", "text": ""},
                }
            )
            for piece in block["pieces"]:
                events.append(
                    {
                        "type": "content_block_delta",
                        "index": index,
                        "delta": {"type": "text_delta", "text": piece},
                    }
                )
        else:
            events.append(
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {
                        "type": "tool_use",
                        "id": block["id"],
                        "name": block["name"],
                        "input": {},
                    },
                }
            )
            raw = json.dumps(block["input"])
            for cut in (raw[: len(raw) // 2], raw[len(raw) // 2 :]):
                events.append(
                    {
                        "type": "content_block_delta",
                        "index": index,
                        "delta": {"type": "input_json_delta", "partial_json": cut},
                    }
                )
        events.append({"type": "content_block_stop", "index": index})
    events += [
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": usage or {"output_tokens": 9},
        },
        {"type": "message_stop"},
    ]
    return sse(*events)


def model_with(handler, model: str = "claude-sonnet-5-5") -> AnthropicModel:
    client = anthropic.AsyncAnthropic(
        api_key="test",
        max_retries=0,
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    return AnthropicModel(model, client=client, fallbacks=False)


def responder(body: str, captured: dict, status: int = 200):
    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return httpx2.Response(status, text=body, headers={"content-type": "text/event-stream"})

    return handler


REQUEST = ModelRequest(
    system=[
        SystemBlock("It is Thursday.", "volatile"),
        SystemBlock("You are the tutor.", "stable", cache=True),
        SystemBlock("About me: backend engineer.", "slow", cache=True),
    ],
    messages=[ModelMessage.text("user", "what is a lock?")],
    tools=[TOOL],
    max_output_tokens=1200,
)


async def test_streams_text_then_emits_parsed_tool_calls_with_content():
    captured: dict = {}
    body = message_stream(
        [
            {"type": "text", "pieces": ["Let me ", "check."]},
            {"type": "tool_use", "id": "toolu_1", "name": "lookup", "input": {"query": "lock"}},
        ],
        stop_reason="tool_use",
    )
    events = [e async for e in model_with(responder(body, captured)).stream(REQUEST)]
    types = [e.type for e in events]
    assert types == ["usage", "text_delta", "text_delta", "usage", "tool_call", "completed"]
    assert events[4].payload == {"id": "toolu_1", "name": "lookup", "arguments": {"query": "lock"}}
    final_usage = events[3].payload
    assert final_usage["final"] is True and final_usage["parts"][0]["output_tokens"] == 9
    completed = events[-1].payload
    assert completed["stop_reason"] == "tool_use"
    assert [b["type"] for b in completed["content"]] == ["text", "tool_use"]

    sent = captured["body"]
    assert [b["text"] for b in sent["system"]] == [
        "You are the tutor.",
        "About me: backend engineer.",
    ]
    assert all(b["cache_control"] == {"type": "ephemeral"} for b in sent["system"])
    assert sent["messages"][0]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert sent["messages"][-1] == {"role": "system", "content": "It is Thursday."}
    assert sent["tools"] == [
        {"name": "lookup", "description": TOOL.description, "input_schema": TOOL.input_schema}
    ]
    assert sent["tool_choice"] == {"type": "auto"}
    assert sent["max_tokens"] == 1200


async def test_tool_results_round_trip_with_their_ids():
    captured: dict = {}
    body = message_stream([{"type": "text", "pieces": ["A lock is..."]}])
    request = ModelRequest(
        system=REQUEST.system,
        messages=[
            ModelMessage.text("user", "what is a lock?"),
            ModelMessage(
                "assistant",
                [{"type": "tool_use", "id": "toolu_1", "name": "lookup", "input": {"query": "x"}}],
            ),
            ModelMessage(
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": "toolu_1",
                        "content": '{"ok": true}',
                        "is_error": False,
                    }
                ],
            ),
        ],
        tools=[TOOL],
        tool_choice="none",
        max_output_tokens=500,
    )
    events = [e async for e in model_with(responder(body, captured)).stream(request)]
    assert events[-1].type == "completed"
    sent = captured["body"]["messages"]
    assert sent[1]["content"][0]["id"] == "toolu_1"
    assert sent[2]["content"][0]["tool_use_id"] == "toolu_1"
    assert sent[2]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert captured["body"]["tool_choice"] == {"type": "none"}
    # The caller's request is never mutated by the cache markers.
    assert "cache_control" not in request.messages[2].content[0]


async def test_server_tools_have_use_limits_and_searches_are_counted():
    captured: dict = {}
    body = message_stream(
        [{"type": "text", "pieces": ["Found."]}],
        usage={"output_tokens": 5, "server_tool_use": {"web_search_requests": 1}},
    )
    request = ModelRequest(
        system=REQUEST.system,
        messages=REQUEST.messages,
        server_tools=["web_search", "web_fetch"],
        max_output_tokens=100,
    )
    events = [e async for e in model_with(responder(body, captured)).stream(request)]
    tools = captured["body"]["tools"]
    assert {t["name"]: (t["type"], t["max_uses"]) for t in tools} == {
        "web_search": ("web_search_20260209", 2),
        "web_fetch": ("web_fetch_20260209", 3),
    }
    final = [e for e in events if e.type == "usage"][-1].payload
    assert final["web_searches"] == 1


async def test_a_cut_off_tool_call_is_never_emitted():
    body = message_stream(
        [{"type": "tool_use", "id": "toolu_1", "name": "lookup", "input": {"query": "l"}}],
        stop_reason="max_tokens",
    )
    events = [e async for e in model_with(responder(body, {})).stream(REQUEST)]
    assert "tool_call" not in [e.type for e in events]
    assert events[-1].payload["stop_reason"] == "max_tokens"


async def test_refusals_and_auth_errors_become_failed_events():
    refused = message_stream([{"type": "text", "pieces": ["I"]}], stop_reason="refusal")
    events = [e async for e in model_with(responder(refused, {})).stream(REQUEST)]
    assert events[-1].type == "failed" and events[-1].payload["code"] == "declined"

    error = json.dumps({"type": "error", "error": {"type": "authentication_error", "message": "x"}})

    def denied(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401, text=error, headers={"content-type": "application/json"})

    events = [e async for e in model_with(denied).stream(REQUEST)]
    assert [e.type for e in events] == ["failed"]
    assert events[0].payload["code"] == "provider_auth"
    assert events[0].payload["not_dispatched"] is True


async def test_unknown_server_tool_is_refused_before_dispatch():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx2.Response(500)

    request = ModelRequest(
        system=[], messages=REQUEST.messages, server_tools=["browse"], max_output_tokens=10
    )
    events = [e async for e in model_with(handler).stream(request)]
    assert events[0].payload["code"] == "tools_unsupported"
    assert events[0].payload["not_dispatched"] is True
    assert calls == []


async def test_a_batched_call_is_submitted_polled_and_read_at_the_batch_rate():
    seen: list[tuple[str, str]] = []
    state = {"status": "in_progress"}
    batch = {
        "id": "msgbatch_1",
        "type": "message_batch",
        "processing_status": "in_progress",
        "request_counts": {"processing": 1, "succeeded": 0, "errored": 0, "canceled": 0,
                           "expired": 0},
        "created_at": "2026-10-23T00:00:00Z",
        "expires_at": "2026-10-24T00:00:00Z",
        "ended_at": None,
        "archived_at": None,
        "cancel_initiated_at": None,
        "results_url": None,
    }  # fmt: skip
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": [{"type": "text", "text": '{"ok": true}'}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 300, "output_tokens": 40},
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.method, request.url.path))
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["requests"][0]["custom_id"] == "call-1"
            assert "stream" not in body["requests"][0]["params"]
            return httpx2.Response(200, json=batch)
        if request.url.path.endswith("/results"):
            line = {"custom_id": "call-1", "result": {"type": "succeeded", "message": message}}
            return httpx2.Response(200, text=json.dumps(line) + "\n")
        ended = state["status"] == "ended"
        url = "https://api.anthropic.com/v1/messages/batches/msgbatch_1/results"
        status = {"processing_status": state["status"], "results_url": url if ended else None}
        return httpx2.Response(200, json={**batch, **status})

    model = model_with(handler)
    assert model.capabilities.batch
    assert await model.submit_batch(REQUEST, "call-1") == "msgbatch_1"
    assert await model.batch_events(REQUEST, "msgbatch_1", "call-1") is None
    state["status"] = "ended"
    events = await model.batch_events(REQUEST, "msgbatch_1", "call-1")
    kinds = [e.type for e in events]
    assert kinds == ["text_delta", "usage", "completed"]
    assert events[0].payload["text"] == '{"ok": true}'
    assert events[1].payload["parts"][0]["batch"] is True
    assert seen[-1] == ("GET", "/v1/messages/batches/msgbatch_1/results")
