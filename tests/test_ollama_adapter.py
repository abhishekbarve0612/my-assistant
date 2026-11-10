"""The Ollama adapter: its own chat API with a context window, keep-alive, thinking off and
a schema-constrained answer, instead of the /v1 endpoint that cut prompts to ~2,000 tokens."""

import asyncio
import json

import httpx2

from assistant.agent.catalog import BUILTIN, Catalog
from assistant.agent.contracts import ModelMessage, ModelRequest, SystemBlock, ToolDefinition
from assistant.agent.providers import Ports
from assistant.agent.providers.ollama import OllamaModel
from assistant.config import Settings

QWEN = next(e for e in BUILTIN if e.id == "ollama-qwen3-8b")
TOOL = ToolDefinition(
    "lookup",
    "Look something up.",
    {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
)


def ndjson(*chunks: dict) -> str:
    return "".join(json.dumps(c) + "\n" for c in chunks)


def model(handler, **kwargs) -> OllamaModel:
    client = httpx2.AsyncClient(base_url="http://ollama/", transport=httpx2.MockTransport(handler))
    return OllamaModel(QWEN, base_url="http://ollama", client=client, **kwargs)


def request(*messages: ModelMessage, system: str = "You are a tutor.", **kwargs) -> ModelRequest:
    return ModelRequest(
        system=[SystemBlock(system, "stable")],
        messages=list(messages),
        max_output_tokens=300,
        **kwargs,
    )


def collect(adapter: OllamaModel, req: ModelRequest) -> list:
    async def run():
        return [event async for event in adapter.stream(req)]

    return asyncio.run(run())


def test_a_chat_goes_to_the_native_api_with_a_window_keep_alive_and_thinking_off():
    seen = {}

    def handler(http):
        seen["path"] = http.url.path
        seen["body"] = json.loads(http.content)
        return httpx2.Response(
            200,
            text=ndjson(
                {"message": {"role": "assistant", "content": "A mutex "}, "done": False},
                {"message": {"role": "assistant", "content": "is a lock."}, "done": False},
                {
                    "message": {"role": "assistant", "content": ""},
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 1500,
                    "eval_count": 9,
                },
            ),
        )

    events = collect(model(handler), request(ModelMessage.text("user", "Mutex?")))
    body = seen["body"]
    assert seen["path"] == "/api/chat"
    assert body["options"] == {"num_ctx": 8192, "num_predict": 300}
    assert body["keep_alive"] == "30m" and body["think"] is False and body["stream"] is True
    assert body["messages"][0] == {"role": "system", "content": "You are a tutor."}  # no /no_think
    text = "".join(e.payload["text"] for e in events if e.type == "text_delta")
    assert text == "A mutex is a lock."
    final = [e for e in events if e.type == "usage"][-1].payload["parts"][0]
    assert final["free"] and final["input_tokens"] == 1500 and final["output_tokens"] == 9
    assert events[-1].type == "completed" and events[-1].payload["stop_reason"] == "end_turn"


def test_the_window_grows_in_steps_for_a_big_request_and_is_capped():
    def handler(http):
        return httpx2.Response(200, text=ndjson({"message": {"content": "ok"}, "done": True}))

    adapter = model(handler, num_ctx=4096, max_ctx=12288)
    big = "x" * 20_000  # about 7,100 tokens by the safe-side count
    collect(adapter, request(ModelMessage.text("user", "hi"), system=big))
    assert adapter._window == 8192
    small = request(ModelMessage.text("user", "hi"))
    body = adapter.body(small)
    assert body["options"]["num_ctx"] == 8192  # never shrinks: a changed window reloads the model
    huge = request(ModelMessage.text("user", "hi"), system="x" * 80_000)
    assert adapter.body(huge)["options"]["num_ctx"] == 12288  # capped at the ceiling


def test_thinking_is_allowed_only_when_the_call_asks_for_more_effort():
    def handler(http):
        return httpx2.Response(200, text=ndjson({"message": {"content": ""}, "done": True}))

    adapter = model(handler)
    assert adapter.body(request(ModelMessage.text("user", "x"), effort="high"))["think"] is True
    assert adapter.body(request(ModelMessage.text("user", "x")))["think"] is False
    assert adapter.body(request(ModelMessage.text("user", "x"), effort="low"))["think"] is False


def test_a_structured_call_sends_the_schema_as_the_format():
    seen = {}
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}

    def handler(http):
        seen["body"] = json.loads(http.content)
        return httpx2.Response(
            200, text=ndjson({"message": {"content": '{"ok": true}'}, "done": True})
        )

    events = collect(
        model(handler), request(ModelMessage.text("user", "Bookmark"), output_schema=schema)
    )
    assert seen["body"]["format"] == schema
    assert seen["body"]["options"]["num_predict"] == 1500  # room for a structured answer
    assert [e.payload["text"] for e in events if e.type == "text_delta"] == ['{"ok": true}']


def test_tool_calls_round_trip_and_results_name_their_tool():
    sent = []

    def handler(http):
        sent.append(json.loads(http.content))
        if len(sent) == 1:
            return httpx2.Response(
                200,
                text=ndjson(
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {"function": {"name": "lookup", "arguments": {"query": "mutex"}}}
                            ],
                        },
                        "done": True,
                        "done_reason": "stop",
                    }
                ),
            )
        return httpx2.Response(200, text=ndjson({"message": {"content": "Found."}, "done": True}))

    adapter = model(handler)
    first = collect(adapter, request(ModelMessage.text("user", "Look up mutex"), tools=[TOOL]))
    call = next(e for e in first if e.type == "tool_call").payload
    assert call["name"] == "lookup" and call["arguments"] == {"query": "mutex"}
    assert first[-1].payload["stop_reason"] == "tool_use"
    assert sent[0]["tools"][0]["function"]["name"] == "lookup"

    content = first[-1].payload["content"]
    second = collect(
        adapter,
        request(
            ModelMessage.text("user", "Look up mutex"),
            ModelMessage("assistant", content),
            ModelMessage(
                "user",
                [{"type": "tool_result", "tool_use_id": call["id"], "content": "a lock"}],
            ),
            tools=[TOOL],
        ),
    )
    messages = sent[1]["messages"]
    assert messages[2]["tool_calls"][0]["function"]["arguments"] == {"query": "mutex"}
    assert messages[3] == {"role": "tool", "content": "a lock", "tool_name": "lookup"}
    assert second[-1].payload["stop_reason"] == "end_turn"


def test_a_missing_model_and_a_down_server_fail_with_the_right_codes():
    def missing(http):
        return httpx2.Response(404, json={"error": "model not found"})

    failed = collect(model(missing), request(ModelMessage.text("user", "hi")))[-1]
    assert failed.type == "failed" and failed.payload["code"] == "model_not_found"

    def down(http):
        raise httpx2.ConnectError("refused", request=http)

    failed = collect(model(down), request(ModelMessage.text("user", "hi")))[-1]
    assert failed.payload["code"] == "provider_unreachable" and failed.payload["not_dispatched"]


def test_ollama_models_are_built_with_the_native_adapter_and_the_settings():
    settings = Settings(ollama_num_ctx=6144, ollama_max_ctx=10240, ollama_keep_alive="10m")
    catalog = Catalog.from_settings(settings)
    port = Ports(catalog).get(QWEN, "light")
    assert isinstance(port, OllamaModel)
    assert (port.num_ctx, port.max_ctx, port.keep_alive) == (6144, 10240, "10m")
