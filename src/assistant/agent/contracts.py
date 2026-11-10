"""The model port: what the assistant asks of any model, and what comes back.

Every adapter (demo, legacy Chatty wrappers, the native Anthropic adapter) takes a
`ModelRequest` and streams `ModelEvent`s. Content blocks use one canonical shape:
`{"type": "text", "text": ...}`, `{"type": "tool_use", "id", "name", "input"}` and
`{"type": "tool_result", "tool_use_id", "content", "is_error"}`.

System content is a list of blocks in three layers. Adapters lay them out stable, then
slow, then volatile, so the cached prefix stays byte-identical between turns.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal, Protocol

Layer = Literal["stable", "slow", "volatile"]
Tier = Literal["conversation", "background", "light", "grading"]
Effort = Literal["low", "medium", "high"]
EventType = Literal["text_delta", "tool_call", "usage", "completed", "failed"]

LAYER_ORDER: dict[str, int] = {"stable": 0, "slow": 1, "volatile": 2}
EVENT_TYPES = frozenset({"text_delta", "tool_call", "usage", "completed", "failed"})


@dataclass(frozen=True)
class SystemBlock:
    text: str
    # stable: role and style policy. slow: About me, goals. volatile: time, bookmark,
    # retrieved context.
    layer: Layer
    # Ask the provider to cache the prefix up to and including this block.
    cache: bool = False


@dataclass(frozen=True)
class ModelMessage:
    role: Literal["user", "assistant"]
    content: list[dict]

    @classmethod
    def text(cls, role: Literal["user", "assistant"], text: str) -> ModelMessage:
        return cls(role, [{"type": "text", "text": text}])

    def plain_text(self) -> str:
        return "".join(b.get("text", "") for b in self.content if b.get("type") == "text")


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: dict


# A turn's whole allowance (spec §7), and the most one call may use.
SERVER_TOOL_MAX_USES = {"web_search": 2, "web_fetch": 3}


def allowed_uses(request: ModelRequest, name: str) -> int:
    if name not in request.server_tools:
        return 0
    cap = SERVER_TOOL_MAX_USES.get(name, 0)
    return max(0, min(cap, request.server_tool_uses.get(name, cap)))


def model_for(models, tier: str, policy: str | None = None):
    """The model serving a tier, or a policy's own model when ASSISTANT_POLICY_MODELS names
    one. The light tier falls back to the background model, so a setup or test that names
    only two tiers keeps working. A model chosen at runtime (the primary chat model) is
    pinned here, so one call is quoted, sent and recorded against the same model."""
    model = models.get(f"policy:{policy}") if policy else None
    if model is None:
        model = models.get(tier)
    if model is None and tier in ("light", "grading"):
        # Both stand in for the background model when the setup names fewer tiers.
        model = models.get("background")
    pinned = getattr(model, "pinned", None)
    return pinned() if callable(pinned) else model


def is_live(model) -> bool:
    """Whether a model is a real one worth asking: paid, or free and live (a local Ollama
    model or a provider's free tier)."""
    return bool(model is not None and (model.capabilities.live or model.capabilities.paid))


@dataclass(frozen=True)
class ModelRequest:
    system: list[SystemBlock]
    messages: list[ModelMessage]
    max_output_tokens: int
    tier: Tier = "conversation"
    role: str = "tutor"
    # How hard the model should think; None leaves it to the provider adapter (low).
    effort: Effort | None = None
    tools: list[ToolDefinition] = field(default_factory=list)
    # Provider-hosted tools, such as web_search and web_fetch.
    server_tools: list[str] = field(default_factory=list)
    # Per-call caps on server tool uses, at most SERVER_TOOL_MAX_USES; the loop lowers them
    # as a turn uses its allowance.
    server_tool_uses: dict[str, int] = field(default_factory=dict)
    # "auto" lets the model choose; "none" keeps the tools visible but asks for an answer.
    tool_choice: Literal["auto", "none"] = "auto"
    # When set, the reply is one JSON object matching this schema (structured output).
    output_schema: dict | None = None
    # Who the call is for: owner, workspace, turn, study session. Never sent to a provider.
    attribution: dict = field(default_factory=dict)

    def ordered_system(self) -> list[SystemBlock]:
        """System blocks in layer order; within a layer the given order is kept."""
        return sorted(self.system, key=lambda block: LAYER_ORDER[block.layer])

    def system_text(self, layer: Layer) -> str:
        return "\n\n".join(b.text for b in self.ordered_system() if b.layer == layer)


@dataclass(frozen=True)
class ModelEvent:
    """One streamed event.

    text_delta {text} · tool_call {id, name, arguments} · usage {parts, web_searches,
    final} where parts are `chatty.pricing.UsagePart` field dicts, one per model call, and
    a later usage event replaces an earlier one · completed {stop_reason, content?} where
    content, when given, is the assistant message's full content to send back in the next
    round (it can hold provider blocks the loop must not rebuild) · failed {code, message,
    retryable, not_dispatched?}.
    """

    type: EventType
    payload: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.type not in EVENT_TYPES:
            raise ValueError(f"unknown model event type: {self.type}")


@dataclass(frozen=True)
class Capabilities:
    native_tools: bool = False
    server_tools: bool = False
    prompt_cache: bool = False
    usage: bool = False
    conservative_quote: bool = False
    # A paid model needs a budget reservation before every call.
    paid: bool = False
    # Can take requests through a batch API (submit_batch / batch_events), at a discount.
    batch: bool = False
    # A real model worth asking. The demo model and an unconfigured tier are not, so work
    # that only makes sense with a model (reviews, job calls) is skipped.
    live: bool = False
    # A small local model (Ollama): a turn offers it a few core tools and fewer rounds, since
    # a long tool list and many steps make small models wander.
    compact: bool = False


class ModelPort(Protocol):
    # The model identifier used for pricing ("demo" for the demo provider).
    model: str
    capabilities: Capabilities

    def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]: ...
