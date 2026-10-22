"""Which model serves each tier, from settings. Demo mode never builds a paid model."""

from __future__ import annotations

from collections.abc import AsyncIterator

from assistant.agent.contracts import Capabilities, ModelEvent, ModelPort, ModelRequest
from assistant.agent.providers.demo import DemoModel
from assistant.config import Settings


class UnconfiguredModel:
    """Stands in for a live tier with no model or key: every call fails before dispatch."""

    capabilities = Capabilities()

    def __init__(self, tier: str, reason: str) -> None:
        self.model = f"unconfigured:{tier}"
        self.reason = reason

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        yield ModelEvent(
            "failed",
            {
                "code": "model_not_configured",
                "message": self.reason,
                "retryable": False,
                "not_dispatched": True,
            },
        )


def build_models(settings: Settings) -> dict[str, ModelPort]:
    if settings.provider_mode == "demo":
        demo = DemoModel()
        return {"conversation": demo, "background": demo}
    return {
        "conversation": _live(settings, "conversation", settings.conversation_model),
        "background": _live(settings, "background", settings.background_model),
    }


def _live(settings: Settings, tier: str, model: str | None) -> ModelPort:
    if not model:
        return UnconfiguredModel(tier, f"Set ASSISTANT_{tier.upper()}_MODEL to use live mode.")
    if settings.anthropic_api_key is None:
        return UnconfiguredModel(tier, "Set ANTHROPIC_API_KEY to use live mode.")
    from assistant.agent.providers.legacy import LegacyModel
    from chatty.providers.anthropic_provider import AnthropicProvider

    provider = AnthropicProvider(model, api_key=settings.anthropic_api_key.get_secret_value())
    return LegacyModel(provider)
