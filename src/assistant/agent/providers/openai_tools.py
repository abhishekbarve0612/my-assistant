"""The tool-capable adapter for OpenAI-compatible Chat Completions.

One adapter serves OpenAI, Ollama (its /v1 endpoint), Groq, Gemini and OpenRouter. It maps
the canonical content blocks onto Chat Completions messages:

    assistant text + tool_use blocks  ->  one assistant message with tool_calls
    user tool_result blocks           ->  one "tool" message per result, then any text
    stable + slow system layers       ->  the system message (a stable prefix, for the
                                          providers' automatic prompt caching)
    volatile layer                    ->  a <context> block on the last user message, or a
                                          trailing user message after tool results

Text streams as it arrives; tool calls are gathered from the stream and emitted once the
reply is complete, so a half-streamed call is never executed. A structured call (an
output_schema) asks for a JSON schema, steps down to a JSON object and then to a prompt
when the provider rejects the format, and sends back only the JSON object. Thinking that
some local models write inline (<think>...</think>) is never shown.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx2

from assistant.agent.catalog import ModelEntry
from assistant.agent.contracts import Capabilities, ModelEvent, ModelRequest
from assistant.agent.providers.legacy import NOT_BILLED, usage_payload
from chatty.pricing import UsagePart
from chatty.providers.base import ProviderError
from chatty.providers.catalog import PROVIDERS
from chatty.providers.openai_compat import ThinkFilter, extract_json, rejects_format

_STOP_REASONS = {"tool_calls": "tool_use", "length": "max_tokens", "stop": "end_turn"}
_JSON_MODES = ("schema", "object", "prompt")
# Local models are slow and short on room: a structured call gets at least this much.
LOCAL_STRUCTURED_FLOOR = 1500
# Qwen3's soft switch: thinking costs local models most of their allowance and a minute of
# waiting, so it is off unless the call asks for medium or high effort.
NO_THINK = "/no_think"
log = logging.getLogger(__name__)


class OpenAIToolsModel:
    def __init__(
        self,
        entry: ModelEntry,
        *,
        base_url: str,
        api_key: str | None = None,
        client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.entry = entry
        self.model = entry.usage_name
        self._label = PROVIDERS[entry.provider].name
        self._free = entry.free
        self._json_mode = "schema" if entry.schema else "object"
        self._review_json_mode = self._json_mode
        # OpenAI's newer models only accept max_completion_tokens.
        self._max_key = "max_completion_tokens" if entry.provider == "openai" else "max_tokens"
        headers = {"X-Title": "Assistant"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        # Local models can be slow to load on first use.
        read = 180.0 if entry.local else 60.0
        self._client = client or httpx2.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers=headers,
            timeout=httpx2.Timeout(read, connect=5.0),
        )
        self.capabilities = Capabilities(
            native_tools=entry.tools,
            server_tools=False,
            # Prefix caching happens on the provider's side; nothing is marked.
            prompt_cache=False,
            usage=True,
            conservative_quote=True,
            paid=not entry.free,
            live=True,
            compact=entry.local,
        )

    # request

    def messages(self, request: ModelRequest) -> list[dict]:
        system = "\n\n".join(
            t for t in (request.system_text("stable"), request.system_text("slow")) if t
        )
        out: list[dict] = [{"role": "system", "content": system}] if system else []
        for message in request.messages:
            if message.role == "assistant":
                out.append(_assistant(message.content))
            else:
                out.extend(_user(message.content))
        volatile = request.system_text("volatile")
        if volatile:
            context = f"<context>\n{volatile}\n</context>"
            last = out[-1] if out else None
            if last and last["role"] == "user" and isinstance(last["content"], str):
                last["content"] = f"{last['content']}\n\n{context}"
            else:
                out.append({"role": "user", "content": context})
        return out

    def body(self, request: ModelRequest, json_mode: str | None = None) -> dict:
        messages = self.messages(request)
        study_policy = request.attribution.get("policy", "").startswith("study_")
        if request.output_schema is not None and (json_mode != "schema" or study_policy):
            # Some gateways accept response_format without enforcing it.
            instruction = (
                "Reply with only a JSON object that matches this JSON schema, and nothing "
                f"else:\n{json.dumps(request.output_schema)}"
            )
            if messages and messages[0]["role"] == "system":
                messages[0] = {
                    **messages[0],
                    "content": f"{messages[0]['content']}\n\n{instruction}",
                }
            else:
                messages.insert(0, {"role": "system", "content": instruction})
        max_tokens = request.max_output_tokens
        if self.entry.local:
            if _soft_think_switch(self.entry.model) and request.effort in (None, "low", "minimal"):
                if messages and messages[0]["role"] == "system":
                    messages[0] = {
                        **messages[0],
                        "content": f"{messages[0]['content']}\n\n{NO_THINK}",
                    }
                else:
                    messages.insert(0, {"role": "system", "content": NO_THINK})
            if request.output_schema is not None:
                max_tokens = max(max_tokens, LOCAL_STRUCTURED_FLOOR)
        body: dict[str, Any] = {
            **self.entry.extra,
            "model": self.entry.model,
            "messages": messages,
            self._max_key: max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if request.effort and "reasoning_effort" in self.entry.extra:
            body["reasoning_effort"] = request.effort
        if request.tools and self.entry.tools:
            body["tools"] = [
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
            body["tool_choice"] = request.tool_choice
        if request.output_schema is not None:
            if json_mode == "schema":
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "result",
                        "schema": request.output_schema,
                        "strict": request.attribution.get("policy") == "study_note_review",
                    },
                }
            elif json_mode == "object":
                body["response_format"] = {"type": "json_object"}
        return body

    # stream

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        if request.server_tools:
            yield _failed("tools_unsupported", "Web search isn't available on this model.")
            return
        if request.tools and not self.entry.tools:
            yield _failed("tools_unsupported", f"{self.entry.label} can't use tools.")
            return
        yield ModelEvent("usage", usage_payload((self._part(None),), final=False))
        try:
            async for event in self._stream(request):
                yield event
        except ProviderError as exc:
            yield ModelEvent(
                "failed",
                {
                    "code": exc.code,
                    "message": exc.message,
                    "retryable": exc.retryable,
                    "not_dispatched": exc.code in NOT_BILLED or isinstance(exc, _Unsent),
                },
            )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        structured = request.output_schema is not None
        strict_review = request.attribution.get("policy") == "study_note_review"
        preferred = self._review_json_mode if strict_review else self._json_mode
        modes = _JSON_MODES[_JSON_MODES.index(preferred) :] if structured else (None,)
        for mode in modes:
            try:
                async for event in self._attempt(request, mode):
                    yield event
                return
            except _FormatRejected:
                fallback = _JSON_MODES[_JSON_MODES.index(mode) + 1]
                if strict_review:
                    self._review_json_mode = fallback
                else:
                    self._json_mode = fallback
        raise ProviderError("provider_error", "No JSON mode worked.", retryable=False)

    async def _attempt(self, request: ModelRequest, mode: str | None):
        structured = request.output_schema is not None
        text = ""
        calls: dict[int, dict] = {}
        usage: dict | None = None
        finish: str | None = None
        think = ThinkFilter()
        try:
            async with self._client.stream(
                "POST", "chat/completions", json=self.body(request, mode)
            ) as response:
                # Capture provider payloads for local debugging. Never log request headers
                # (which contain API keys); this logs only response bodies and metadata.
                if response.status_code >= 400:
                    await response.aread()
                    log.warning(
                        "Model API response provider=%s model=%s status=%s body=%s",
                        self._label, self.entry.model, response.status_code,
                        response.text[:12000],
                    )
                else:
                    log.info(
                        "Model API response provider=%s model=%s status=%s",
                        self._label, self.entry.model, response.status_code,
                    )
                if response.status_code >= 400:
                    if (
                        response.status_code == 400
                        and mode in ("schema", "object")
                        and rejects_format(response)
                    ):
                        raise _FormatRejected
                    raise _status_error(response, self._label, self.entry.model)
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    if chunk.get("error"):
                        log.error(
                            "Model API stream error provider=%s model=%s policy=%s response=%s",
                            self._label, self.entry.model, request.attribution.get("policy"),
                            json.dumps(chunk, ensure_ascii=False)[:12000],
                        )
                        raise ProviderError(
                            "provider_error",
                            f"{self._label} returned an error mid-reply.",
                            retryable=True,
                        )
                    usage = chunk.get("usage") or usage
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        piece = delta.get("content")
                        if piece and (shown := think.feed(piece)):
                            text += shown
                            if not structured:
                                yield ModelEvent("text_delta", {"text": shown})
                        for position, call in enumerate(delta.get("tool_calls") or []):
                            _gather(calls, call, position)
                        finish = choice.get("finish_reason") or finish
        except httpx2.ConnectError as exc:
            raise _Unsent(
                "provider_unreachable", f"Couldn't reach {self._label}.", retryable=True
            ) from exc
        except (httpx2.TimeoutException, httpx2.TransportError) as exc:
            raise ProviderError(
                "provider_unreachable", f"Couldn't reach {self._label}.", retryable=True
            ) from exc
        except json.JSONDecodeError as exc:
            raise ProviderError(
                "provider_error", f"{self._label} sent an unreadable reply.", retryable=True
            ) from exc
        if rest := think.close():
            text += rest
            if not structured:
                yield ModelEvent("text_delta", {"text": rest})
        log.info(
            "Model API completed provider=%s model=%s policy=%s finish=%s chars=%d response=%s",
            self._label, self.entry.model, request.attribution.get("policy"), finish,
            len(text), text[:12000],
        )
        if structured:
            text = extract_json(text)
            yield ModelEvent("text_delta", {"text": text})

        yield ModelEvent("usage", usage_payload((self._part(usage),), final=True))
        if finish == "content_filter":
            yield ModelEvent(
                "failed",
                {"code": "declined", "message": "The model declined this.", "retryable": False},
            )
            return
        content: list[dict] = [{"type": "text", "text": text}] if text else []
        tool_uses = []
        if finish != "length":
            for index in sorted(calls):
                call = calls[index]
                try:
                    arguments = json.loads(call["arguments"] or "{}")
                except json.JSONDecodeError:
                    arguments = {"_unparsed": call["arguments"]}
                if not isinstance(arguments, dict):
                    arguments = {"value": arguments}
                block = {
                    "type": "tool_use",
                    "id": call["id"] or f"call_{index}",
                    "name": call["name"],
                    "input": arguments,
                }
                tool_uses.append(block)
        content += tool_uses
        for block in tool_uses:
            yield ModelEvent(
                "tool_call",
                {"id": block["id"], "name": block["name"], "arguments": block["input"]},
            )
        stop = "tool_use" if tool_uses else _STOP_REASONS.get(finish or "stop", "end_turn")
        yield ModelEvent("completed", {"stop_reason": stop, "content": content})

    def _part(self, usage: dict | None) -> UsagePart:
        if not usage:
            return UsagePart(self.model, free=self._free, reported=False)
        prompt = usage.get("prompt_tokens") or 0
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        return UsagePart(
            self.model,
            input_tokens=max(prompt - cached, 0),
            cache_read_tokens=cached,
            output_tokens=usage.get("completion_tokens"),
            free=self._free,
        )

    async def aclose(self) -> None:
        await self._client.aclose()


class _Unsent(ProviderError):
    """The connection failed before the request was sent: nothing can have been billed."""


class _FormatRejected(Exception):
    """The provider refused the JSON mode, not the request."""


def _failed(code: str, message: str) -> ModelEvent:
    return ModelEvent(
        "failed", {"code": code, "message": message, "retryable": False, "not_dispatched": True}
    )


def _gather(calls: dict[int, dict], delta: dict, position: int) -> None:
    index = delta.get("index", position)
    call = calls.setdefault(index, {"id": "", "name": "", "arguments": ""})
    if delta.get("id"):
        call["id"] = delta["id"]
    function = delta.get("function") or {}
    if function.get("name"):
        call["name"] = function["name"]
    arguments = function.get("arguments")
    if isinstance(arguments, dict):  # some servers send the whole object at once
        call["arguments"] = json.dumps(arguments)
    elif arguments:
        call["arguments"] += arguments


def _assistant(content: list[dict]) -> dict:
    text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
    calls = [
        {
            "id": b["id"],
            "type": "function",
            "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {})},
        }
        for b in content
        if b.get("type") == "tool_use"
    ]
    message: dict = {"role": "assistant", "content": text or None}
    if calls:
        message["tool_calls"] = calls
    return message


def _user(content: list[dict]) -> list[dict]:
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
            out.append({"role": "tool", "tool_call_id": block["tool_use_id"], "content": result})
    text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
    if text:
        out.append({"role": "user", "content": text})
    return out


def _status_error(response: httpx2.Response, label: str, model: str) -> ProviderError:
    code = response.status_code
    if code in (401, 403):
        return ProviderError("provider_auth", f"{label} rejected the credentials.", retryable=False)
    if code == 404:
        return ProviderError(
            "model_not_found", f"{label} doesn't know the model {model!r}.", retryable=False
        )
    if code == 429:
        return ProviderError("rate_limited", f"{label} is busy. Try again shortly.", retryable=True)
    return ProviderError(
        "provider_error", f"{label} returned an error ({code}).", retryable=code >= 500
    )


def _soft_think_switch(model: str) -> bool:
    """Hybrid Qwen3 models honour /no_think; later thinking-only variants do not need it."""
    name = model.lower()
    return name.startswith("qwen3") and "thinking" not in name and "instruct" not in name
