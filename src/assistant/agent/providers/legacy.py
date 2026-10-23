"""ModelPort wrappers over Chatty's direct-chat providers.

A Chatty `Provider` streams text and reports usage, but has no native tool contract, so a
wrapped provider advertises native_tools=False and is used for direct chat only: tool
definitions in the request are refused rather than silently ignored. System blocks map
onto Chatty's stable/slow/volatile slots, which its Anthropic provider already lays out
with cache points after the stable and slow layers.
"""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator

from assistant.agent.contracts import Capabilities, ModelEvent, ModelRequest
from chatty.pricing import UsagePart
from chatty.providers.base import ChatMessage, Provider, ProviderError, SpeakerRequest

# Provider errors that mean the request was refused before any generation.
NOT_BILLED = frozenset({"provider_auth", "rate_limited"})


def to_speaker_request(request: ModelRequest, effort: str = "low") -> SpeakerRequest:
    messages: list[ChatMessage] = []
    for message in request.messages:
        text = message.plain_text()
        # Chatty's providers expect alternating turns; merge any repeated role.
        if messages and messages[-1].role == message.role:
            messages[-1] = ChatMessage(message.role, messages[-1].content + "\n\n" + text)
        else:
            messages.append(ChatMessage(message.role, text))
    return SpeakerRequest(
        stable_system=request.system_text("stable"),
        slow_system=request.system_text("slow"),
        volatile_system=request.system_text("volatile"),
        messages=tuple(messages),
        max_tokens=request.max_output_tokens,
        effort=effort,
    )


def usage_payload(parts: tuple[UsagePart, ...], *, final: bool) -> dict:
    return {
        "parts": [dataclasses.asdict(p) for p in parts],
        "web_searches": 0,
        "final": final,
    }


class LegacyModel:
    """Direct chat through a Chatty provider (Anthropic or OpenAI-compatible)."""

    def __init__(self, provider: Provider, *, paid: bool = True, effort: str = "low") -> None:
        self.provider = provider
        self.model = provider.model
        self.effort = effort
        self.capabilities = Capabilities(
            native_tools=False,
            server_tools=False,
            prompt_cache=provider.name == "anthropic",
            usage=True,
            conservative_quote=True,
            paid=paid,
            live=True,
        )

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        if request.tools or request.server_tools:
            yield ModelEvent(
                "failed",
                {
                    "code": "tools_unsupported",
                    "message": "This model only supports direct chat, not tools.",
                    "retryable": False,
                    "not_dispatched": True,
                },
            )
            return
        try:
            async for event in self.provider.stream(to_speaker_request(request, self.effort)):
                if event.kind == "text":
                    yield ModelEvent("text_delta", {"text": event.text})
                elif event.kind == "usage":
                    yield ModelEvent("usage", usage_payload(event.usage, final=False))
                elif event.kind == "done":
                    yield ModelEvent("usage", usage_payload(event.usage, final=True))
                    yield ModelEvent("completed", {"stop_reason": "end_turn"})
                elif event.kind == "declined":
                    yield ModelEvent("usage", usage_payload(event.usage, final=True))
                    yield ModelEvent(
                        "failed",
                        {
                            "code": "declined",
                            "message": "The model declined to answer this.",
                            "retryable": False,
                        },
                    )
        except ProviderError as exc:
            yield ModelEvent(
                "failed",
                {
                    "code": exc.code,
                    "message": exc.message,
                    "retryable": exc.retryable,
                    # Refused before generating anything, so nothing was billed.
                    "not_dispatched": exc.code in NOT_BILLED,
                },
            )
