"""The native, tool-capable Anthropic adapter.

Configuration, error mapping, usage parsing and the cache layout come from the
allowlisted Chatty provider. Layout, so the prefix stays byte-identical between rounds
and turns:

    tools (fixed order) · system: stable [cache] · slow [cache]
    messages: history ... last message [cache]
    then the volatile layer, as a mid-conversation system message (or, for models without
    one, a trailing text block in the last user message, after the breakpoint)

Text streams as it arrives. Tool calls are emitted once the message is complete, from the
SDK's parsed final message, so a half-streamed tool input is never executed. The final
assistant content (including any thinking or server-tool blocks) rides on `completed`, so
the loop sends it back unchanged in the next round.
"""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator

import anthropic

from assistant.agent.contracts import Capabilities, ModelEvent, ModelRequest, allowed_uses
from assistant.agent.costs import FETCH_CONTENT_TOKENS
from assistant.agent.providers.legacy import NOT_BILLED, usage_payload
from chatty.providers.anthropic_provider import (
    _CACHE,
    _FALLBACK_BETA,
    _FALLBACK_MODELS,
    _SYSTEM_ROLE_MODELS,
    _final_usage,
    _mapped_errors,
    _part,
    _rejects_system_role,
)
from chatty.providers.base import ProviderError

# Provider-hosted tools and their per-turn use limits (spec §7).
SERVER_TOOLS = {
    "web_search": {"type": "web_search_20260209", "name": "web_search"},
    "web_fetch": {
        "type": "web_fetch_20260209",
        "name": "web_fetch",
        "max_content_tokens": FETCH_CONTENT_TOKENS,
    },
}


class AnthropicModel:
    def __init__(
        self,
        model: str,
        *,
        api_key: str | None = None,
        client: anthropic.AsyncAnthropic | None = None,
        effort: str = "low",
        fallbacks: bool = True,
    ) -> None:
        self._client = client or anthropic.AsyncAnthropic(
            api_key=api_key, timeout=anthropic.Timeout(60.0, connect=5.0), max_retries=1
        )
        self.model = model
        self.effort = effort
        self._fallbacks = fallbacks and model in _FALLBACK_MODELS
        self._system_role = model in _SYSTEM_ROLE_MODELS
        self.capabilities = Capabilities(
            native_tools=True,
            server_tools=True,
            prompt_cache=True,
            usage=True,
            conservative_quote=True,
            paid=True,
            live=True,
            batch=True,
        )

    def params(self, request: ModelRequest) -> dict:
        system = []
        volatile = []
        for block in request.ordered_system():
            if block.layer == "volatile":
                volatile.append(block.text)
                continue
            entry: dict = {"type": "text", "text": block.text}
            if block.cache:
                entry["cache_control"] = _CACHE
            system.append(entry)

        messages: list[dict] = [
            {"role": m.role, "content": [dict(b) for b in m.content]} for m in request.messages
        ]
        if messages:
            last = messages[-1]
            last["content"][-1] = {**last["content"][-1], "cache_control": _CACHE}
        volatile_text = "\n\n".join(volatile)
        if volatile_text:
            if self._system_role:
                messages.append({"role": "system", "content": volatile_text})
            elif messages and messages[-1]["role"] == "user":
                messages[-1]["content"].append(
                    {"type": "text", "text": f"<context>\n{volatile_text}\n</context>"}
                )

        params: dict = {
            "model": self.model,
            "max_tokens": request.max_output_tokens,
            "system": system,
            "messages": messages,
            "output_config": {"effort": request.effort or self.effort},
        }
        if request.output_schema is not None:
            params["output_config"]["format"] = {
                "type": "json_schema",
                "schema": request.output_schema,
            }
        tools = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in request.tools
        ]
        for name in request.server_tools:
            if name not in SERVER_TOOLS:
                raise ProviderError(
                    "tools_unsupported", f"Unknown server tool: {name}.", retryable=False
                )
            uses = allowed_uses(request, name)
            if uses:
                tools.append({**SERVER_TOOLS[name], "max_uses": uses})
        if tools:
            params["tools"] = tools
            params["tool_choice"] = {"type": request.tool_choice}
        return params

    def _open(self, params: dict):
        if self._fallbacks:
            return self._client.beta.messages.stream(
                **params, betas=[_FALLBACK_BETA], fallbacks="default"
            )
        return self._client.messages.stream(**params)

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        try:
            try:
                async for event in self._stream(request):
                    yield event
            except anthropic.BadRequestError as exc:
                # Rejected before any output, so the other layout is safe to try.
                if not (self._system_role and _rejects_system_role(exc)):
                    with _mapped_errors():
                        raise
                self._system_role = False
                async for event in self._stream(request):
                    yield event
        except ProviderError as exc:
            yield ModelEvent(
                "failed",
                {
                    "code": exc.code,
                    "message": exc.message,
                    "retryable": exc.retryable,
                    "not_dispatched": exc.code in NOT_BILLED or exc.code == "tools_unsupported",
                },
            )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        params = self.params(request)
        with _mapped_errors(passthrough=(anthropic.BadRequestError,)):
            async with self._open(params) as stream:
                async for event in stream:
                    if event.type == "content_block_delta" and event.delta.type == "text_delta":
                        yield ModelEvent("text_delta", {"text": event.delta.text})
                    elif event.type == "message_start":
                        part = _part(event.message.model, event.message.usage, None)
                        yield ModelEvent("usage", usage_payload((part,), final=False))
                final = await stream.get_final_message()
        for event in _final_events(final):
            yield event

    # Message Batches (V4 task H5): no server-side fallback there, and no streaming.

    async def submit_batch(self, request: ModelRequest, custom_id: str) -> str:
        params = self.params(request)
        with _mapped_errors():
            batch = await self._client.messages.batches.create(
                requests=[{"custom_id": custom_id, "params": params}]
            )
        return batch.id

    async def batch_events(
        self, request: ModelRequest, batch_id: str, custom_id: str
    ) -> list[ModelEvent] | None:
        """The call's events once the batch has ended, or None while it is still running."""
        with _mapped_errors():
            batch = await self._client.messages.batches.retrieve(batch_id)
            if batch.processing_status != "ended":
                return None
            async for item in await self._client.messages.batches.results(batch_id):
                if item.custom_id != custom_id:
                    continue
                if item.result.type == "succeeded":
                    events = list(_final_events(item.result.message, batch=True))
                    text = "".join(b.text for b in item.result.message.content if b.type == "text")
                    return [ModelEvent("text_delta", {"text": text}), *events]
                # errored, canceled or expired: nothing was charged.
                return [_batch_failure(item.result.type)]
        return [_batch_failure("missing")]


def _batch_failure(kind: str) -> ModelEvent:
    return ModelEvent(
        "failed",
        {
            "code": "batch_" + kind,
            "message": f"The batched call did not finish ({kind}).",
            "retryable": False,
            "not_dispatched": True,
        },
    )


def _final_events(final, *, batch: bool = False):
    """Usage, any refusal, tool calls and the completed content of a final message."""
    parts = _final_usage(final)
    if batch:
        parts = tuple(dataclasses.replace(p, batch=True) for p in parts)
    payload = usage_payload(parts, final=True)
    server_use = getattr(final.usage, "server_tool_use", None)
    payload["web_searches"] = int(getattr(server_use, "web_search_requests", 0) or 0)
    payload["web_fetches"] = int(getattr(server_use, "web_fetch_requests", 0) or 0)
    yield ModelEvent("usage", payload)
    if final.stop_reason == "refusal":
        yield ModelEvent(
            "failed",
            {"code": "declined", "message": "The model declined this.", "retryable": False},
        )
        return
    content = [block.model_dump(mode="json", exclude_none=True) for block in final.content]
    if final.stop_reason != "max_tokens":
        for block in final.content:
            if block.type == "tool_use":
                yield ModelEvent(
                    "tool_call",
                    {"id": block.id, "name": block.name, "arguments": block.input},
                )
    yield ModelEvent("completed", {"stop_reason": final.stop_reason, "content": content})
