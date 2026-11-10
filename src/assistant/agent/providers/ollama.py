"""The Ollama adapter: Ollama's own chat API, not its OpenAI-compatible /v1 endpoint.

The /v1 endpoint cannot set the context size, so Ollama cut every prompt to its default
window (about 2,000 tokens on the owner's Mac): the rules and tools at the front of a
30 KB prompt never reached the model. The native API takes what /v1 ignores:

    options.num_ctx   the context window, sized to the request and never below the floor
    keep_alive        how long the model stays loaded between turns (no cold start each time)
    think             thinking off unless the call asks for medium or high effort
    format            a JSON schema the output is constrained to, instead of a prompt

The canonical blocks map the same way as in openai_tools.py. Text streams as it arrives;
tool calls arrive whole and are emitted once the reply is complete. A reply whose prompt
filled the window is logged, since the model then lost the start of it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx2

from assistant.agent.catalog import ModelEntry
from assistant.agent.contracts import Capabilities, ModelEvent, ModelRequest
from assistant.agent.providers.legacy import usage_payload
from assistant.agent.providers.openai_tools import (
    LOCAL_STRUCTURED_FLOOR,
    _failed,
    _soft_think_switch,
    _Unsent,
)
from chatty.pricing import UsagePart
from chatty.providers.base import ProviderError
from chatty.providers.openai_compat import ThinkFilter, extract_json

log = logging.getLogger(__name__)

_DONE_REASONS = {"length": "max_tokens", "stop": "end_turn"}
CTX_STEP = 1024
# A rough, safe-side count: code and JSON average fewer than 3 characters a token.
CHARS_PER_TOKEN = 2.8
# Left for the reply on top of the prompt.
OUTPUT_MARGIN = 256


class OllamaModel:
    def __init__(
        self,
        entry: ModelEntry,
        *,
        base_url: str,
        num_ctx: int = 8192,
        max_ctx: int = 16384,
        keep_alive: str = "30m",
        client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.entry = entry
        self.model = entry.usage_name
        self.num_ctx = num_ctx
        self.max_ctx = max(max_ctx, num_ctx)
        self.keep_alive = keep_alive
        # The largest window used so far: a model reloads when the window changes, so it only
        # ever grows within a run.
        self._window = num_ctx
        self._client = client or httpx2.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers={"X-Title": "Assistant"},
            # A local model can take minutes to load on first use.
            timeout=httpx2.Timeout(180.0, connect=5.0),
        )
        self.capabilities = Capabilities(
            native_tools=entry.tools,
            server_tools=False,
            prompt_cache=False,
            usage=True,
            conservative_quote=True,
            paid=False,
            live=True,
            compact=True,
        )

    # request

    def messages(self, request: ModelRequest) -> list[dict]:
        system = "\n\n".join(
            t for t in (request.system_text("stable"), request.system_text("slow")) if t
        )
        out: list[dict] = [{"role": "system", "content": system}] if system else []
        names: dict[str, str] = {}
        for message in request.messages:
            if message.role == "assistant":
                out.append(_assistant(message.content, names))
            else:
                out.extend(_user(message.content, names))
        volatile = request.system_text("volatile")
        if volatile:
            context = f"<context>\n{volatile}\n</context>"
            last = out[-1] if out else None
            if last and last["role"] == "user" and isinstance(last["content"], str):
                last["content"] = f"{last['content']}\n\n{context}"
            else:
                out.append({"role": "user", "content": context})
        return out

    def window(self, body_messages: list[dict], tools: list[dict], reply_tokens: int) -> int:
        """The context window for this call: the configured one, grown in steps when the
        request would not fit, up to the ceiling."""
        chars = len(json.dumps(body_messages, ensure_ascii=False)) + len(
            json.dumps(tools, ensure_ascii=False)
        )
        need = int(chars / CHARS_PER_TOKEN) + reply_tokens + OUTPUT_MARGIN
        wanted = -(-need // CTX_STEP) * CTX_STEP
        self._window = min(self.max_ctx, max(self._window, wanted))
        if need > self.max_ctx:
            log.warning(
                "%s: this request needs about %d tokens but the window is capped at %d "
                "(ASSISTANT_OLLAMA_MAX_CTX); the start of it will be cut",
                self.entry.model,
                need,
                self.max_ctx,
            )
        return self._window

    def body(self, request: ModelRequest) -> dict:
        messages = self.messages(request)
        max_tokens = request.max_output_tokens
        if request.output_schema is not None:
            max_tokens = max(max_tokens, LOCAL_STRUCTURED_FLOOR)
        tools = []
        if request.tools and self.entry.tools:
            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in request.tools
            ]
        body: dict[str, Any] = {
            "model": self.entry.model,
            "messages": messages,
            "stream": True,
            "keep_alive": self.keep_alive,
            "options": {
                "num_ctx": self.window(messages, tools, max_tokens),
                "num_predict": max_tokens,
            },
        }
        if _soft_think_switch(self.entry.model):
            # Hybrid models think unless told not to: thinking costs a local model most of
            # its allowance and a minute of waiting.
            body["think"] = request.effort in ("medium", "high")
        if tools:
            body["tools"] = tools
        if request.output_schema is not None:
            body["format"] = request.output_schema
        return body

    # stream

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        if request.server_tools:
            yield _failed("tools_unsupported", "Web search isn't available on this model.")
            return
        if request.tools and not self.entry.tools:
            yield _failed("tools_unsupported", f"{self.entry.label} can't use tools.")
            return
        yield ModelEvent("usage", usage_payload((self._part(None, None),), final=False))
        try:
            async for event in self._attempt(request):
                yield event
        except ProviderError as exc:
            yield ModelEvent(
                "failed",
                {
                    "code": exc.code,
                    "message": exc.message,
                    "retryable": exc.retryable,
                    "not_dispatched": isinstance(exc, _Unsent),
                },
            )

    async def _attempt(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        structured = request.output_schema is not None
        body = self.body(request)
        text = ""
        calls: list[dict] = []
        final: dict = {}
        think = ThinkFilter()
        try:
            async with self._client.stream("POST", "api/chat", json=body) as response:
                if response.status_code >= 400:
                    detail = (await response.aread()).decode("utf-8", "replace")
                    raise _status_error(response.status_code, detail, self.entry.model)
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise ProviderError(
                            "provider_error", "Ollama returned an error mid-reply.", retryable=True
                        )
                    message = chunk.get("message") or {}
                    piece = message.get("content")
                    if piece and (shown := think.feed(piece)):
                        text += shown
                        if not structured:
                            yield ModelEvent("text_delta", {"text": shown})
                    for call in message.get("tool_calls") or []:
                        calls.append(call.get("function") or {})
                    if chunk.get("done"):
                        final = chunk
                        break
        except httpx2.ConnectError as exc:
            raise _Unsent("provider_unreachable", "Couldn't reach Ollama.", retryable=True) from exc
        except (httpx2.TimeoutException, httpx2.TransportError) as exc:
            raise ProviderError(
                "provider_unreachable", "Couldn't reach Ollama.", retryable=True
            ) from exc
        except json.JSONDecodeError as exc:
            raise ProviderError(
                "provider_error", "Ollama sent an unreadable reply.", retryable=True
            ) from exc
        if rest := think.close():
            text += rest
            if not structured:
                yield ModelEvent("text_delta", {"text": rest})
        if structured:
            text = extract_json(text)
            yield ModelEvent("text_delta", {"text": text})
        window = body["options"]["num_ctx"]
        prompt_tokens = final.get("prompt_eval_count")
        if prompt_tokens is not None and prompt_tokens >= window - 8:
            log.warning(
                "%s: the prompt filled the %d-token window; the start of it was cut",
                self.entry.model,
                window,
            )
        yield ModelEvent("usage", usage_payload((self._part(final, window),), final=True))
        content: list[dict] = [{"type": "text", "text": text}] if text else []
        tool_uses = []
        if final.get("done_reason") != "length":
            for index, call in enumerate(calls):
                arguments = call.get("arguments") or {}
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments or "{}")
                    except json.JSONDecodeError:
                        arguments = {"_unparsed": arguments}
                if not isinstance(arguments, dict):
                    arguments = {"value": arguments}
                tool_uses.append(
                    {
                        "type": "tool_use",
                        "id": f"call_{index}",
                        "name": call.get("name", ""),
                        "input": arguments,
                    }
                )
        content += tool_uses
        for block in tool_uses:
            yield ModelEvent(
                "tool_call",
                {"id": block["id"], "name": block["name"], "arguments": block["input"]},
            )
        stop = (
            "tool_use"
            if tool_uses
            else _DONE_REASONS.get(final.get("done_reason") or "stop", "end_turn")
        )
        yield ModelEvent("completed", {"stop_reason": stop, "content": content})

    def _part(self, final: dict | None, window: int | None) -> UsagePart:
        if not final or final.get("prompt_eval_count") is None:
            return UsagePart(self.model, free=True, reported=False)
        return UsagePart(
            self.model,
            input_tokens=final.get("prompt_eval_count"),
            output_tokens=final.get("eval_count"),
            free=True,
        )

    async def aclose(self) -> None:
        await self._client.aclose()


def _assistant(content: list[dict], names: dict[str, str]) -> dict:
    text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
    calls = []
    for block in content:
        if block.get("type") == "tool_use":
            names[block["id"]] = block["name"]
            calls.append(
                {"function": {"name": block["name"], "arguments": block.get("input") or {}}}
            )
    message: dict = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = calls
    return message


def _user(content: list[dict], names: dict[str, str]) -> list[dict]:
    out = []
    for block in content:
        if block.get("type") == "tool_result":
            result = block.get("content")
            if isinstance(result, list):
                result = "".join(
                    b.get("text", "") if isinstance(b, dict) else str(b) for b in result
                )
            elif not isinstance(result, str):
                result = json.dumps(result)
            if block.get("is_error"):
                result = f"Error: {result}"
            message = {"role": "tool", "content": result}
            if name := names.get(block.get("tool_use_id", "")):
                message["tool_name"] = name
            out.append(message)
    text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
    if text:
        out.append({"role": "user", "content": text})
    return out


def _status_error(code: int, detail: str, model: str) -> ProviderError:
    if code == 404:
        return ProviderError(
            "model_not_found",
            f"Ollama doesn't have {model!r}: run `ollama pull {model}`.",
            retryable=False,
        )
    if "does not support tools" in detail:
        return ProviderError("tools_unsupported", f"{model} can't use tools.", retryable=False)
    return ProviderError(
        "provider_error", f"Ollama returned an error ({code}).", retryable=code >= 500
    )
