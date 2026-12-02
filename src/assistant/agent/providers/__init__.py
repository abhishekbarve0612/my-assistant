"""Which model serves each tier, from settings. Demo mode never builds a paid model.

Live mode resolves each tier through the model catalog (agent/catalog.py):

    conversation  the owner's choice in the app, else ASSISTANT_PRIMARY_MODEL, else the
                  first available free model; ASSISTANT_FALLBACK_MODEL stands in when that
                  model can't be reached right now
    background    ASSISTANT_BACKGROUND_MODEL, else the primary default
    light         ASSISTANT_LIGHT_MODEL, else the background model: background preparation
                  (recall cards, summaries, memory) that runs on a local model by default
    grading       ASSISTANT_GRADING_MODEL, else the background model: marking an answer
                  during a drill or mock interview, where speed and cost matter
    policy:<name> ASSISTANT_POLICY_MODELS entries, for single policies

The conversation tier and Study Coach's gateway routing follow the model picker at runtime.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable

from assistant.agent.catalog import GATEWAY_PROVIDERS, Catalog, ModelEntry
from assistant.agent.contracts import Capabilities, ModelEvent, ModelPort, ModelRequest
from assistant.agent.providers.demo import DemoModel
from assistant.config import Settings
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database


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


class ModelChoices:
    """The primary chat model the owner picked in the app (migration 900)."""

    def __init__(self, db: Database, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock

    def current(self, ctx: OwnerContext | None = None) -> str | None:
        """The owner's choice. Without a context, the latest one: the app has one owner."""
        with self.db.read() as conn:
            if ctx is None:
                row = conn.execute(
                    "SELECT primary_model FROM model_choices ORDER BY updated_at DESC LIMIT 1"
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT primary_model FROM model_choices WHERE owner_id = ?",
                    (ctx.owner_id,),
                ).fetchone()
        return row[0] if row else None

    def set(self, ctx: OwnerContext, model: str | None) -> None:
        with self.db.write() as conn:
            if model is None:
                conn.execute("DELETE FROM model_choices WHERE owner_id = ?", (ctx.owner_id,))
                return
            conn.execute(
                "INSERT INTO model_choices (owner_id, primary_model, updated_at)"
                " VALUES (?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET"
                " primary_model = excluded.primary_model, updated_at = excluded.updated_at",
                (ctx.owner_id, model, stamp(self.clock.now())),
            )


class Ports:
    """Builds one adapter per model and keeps it, so clients are reused."""

    def __init__(self, catalog: Catalog) -> None:
        self.catalog = catalog
        self._built: dict[str, ModelPort] = {}

    def get(self, entry: ModelEntry, tier: str) -> ModelPort:
        if entry.id not in self._built:
            self._built[entry.id] = self._build(entry, tier)
        return self._built[entry.id]

    def _build(self, entry: ModelEntry, tier: str) -> ModelPort:
        key = self.catalog.keys.get(entry.provider)
        if entry.provider == "anthropic":
            if not key:
                return UnconfiguredModel(tier, "Set ANTHROPIC_API_KEY to use live mode.")
            from assistant.agent.providers.anthropic import AnthropicModel

            return AnthropicModel(entry.model, api_key=key)
        if entry.provider != "ollama" and (reason := self.catalog.unavailable(entry)):
            return UnconfiguredModel(tier, reason)
        if entry.provider == "ollama":
            from assistant.agent.providers.ollama import OllamaModel

            return OllamaModel(
                entry,
                base_url=self.catalog.base_url(entry),
                num_ctx=self.catalog.ollama_num_ctx,
                max_ctx=self.catalog.ollama_max_ctx,
                keep_alive=self.catalog.ollama_keep_alive,
            )
        from assistant.agent.providers.openai_tools import OpenAIToolsModel

        return OpenAIToolsModel(entry, base_url=self.catalog.base_url(entry), api_key=key)


class FallbackModel:
    """The fallback model, standing in for a primary that can't be reached: `fallback_note`
    says why, and the turn shows it."""

    def __init__(self, inner: ModelPort, note: str) -> None:
        self.inner = inner
        self.fallback_note = note
        self.model = inner.model
        self.capabilities = inner.capabilities

    def __getattr__(self, name: str):
        return getattr(self.inner, name)

    def stream(self, request: ModelRequest):
        return self.inner.stream(request)


class ChoosableModel:
    """The conversation tier: whichever model is chosen when a call is made. Callers pin it
    (`model_for` does) so a call is quoted, sent and recorded against one model."""

    def __init__(
        self,
        catalog: Catalog,
        ports: Ports,
        *,
        default: str | None,
        fallback: str | None = None,
        choices: ModelChoices | None = None,
    ) -> None:
        self.catalog = catalog
        self.ports = ports
        self.default = default
        self.fallback = fallback
        self.choices = choices

    def chosen(self) -> str | None:
        """The model name in force: the owner's choice, else the .env default."""
        stored = self.choices.current() if self.choices is not None else None
        return stored or self.default

    def entry(self) -> ModelEntry | None:
        name = self.chosen()
        if name:
            try:
                return self.catalog.resolve(name)
            except ValueError:
                return None
        return self.catalog.first_available(free_only=True)

    def pinned(self) -> ModelPort:
        entry = self.entry()
        if entry is None:
            name = self.chosen()
            if name:
                return UnconfiguredModel("conversation", f"Unknown model: {name}.")
            return UnconfiguredModel(
                "conversation",
                "No chat model is available: set ASSISTANT_PRIMARY_MODEL and its key, or "
                "start Ollama.",
            )
        reason = self.catalog.unavailable(entry)
        if reason and self.fallback:
            try:
                backup = self.catalog.resolve(self.fallback)
            except ValueError:
                backup = None
            if (
                backup is not None
                and backup.id != entry.id
                and not self.catalog.unavailable(backup)
            ):
                note = f"Answered by {backup.label}: {entry.label} isn't available. {reason}"
                return FallbackModel(self.ports.get(backup, "conversation"), note)
        return self.ports.get(entry, "conversation")

    @property
    def model(self) -> str:
        return self.pinned().model

    @property
    def capabilities(self) -> Capabilities:
        return self.pinned().capabilities

    def stream(self, request: ModelRequest):
        return self.pinned().stream(request)


class _StudyCoachModel:
    def __init__(self, select: Callable[[], ModelPort]) -> None:
        self.select = select

    def pinned(self) -> ModelPort:
        return self.select()

    @property
    def model(self) -> str:
        return self.pinned().model

    @property
    def capabilities(self) -> Capabilities:
        return self.pinned().capabilities

    def stream(self, request: ModelRequest):
        return self.pinned().stream(request)


def build_models(
    settings: Settings,
    db: Database | None = None,
    catalog: Catalog | None = None,
    clock: Clock | None = None,
) -> dict[str, ModelPort]:
    if settings.provider_mode == "demo":
        demo = DemoModel()
        return {"conversation": demo, "background": demo, "light": demo}
    catalog = catalog or Catalog.from_settings(settings)
    ports = Ports(catalog)

    def fixed(tier: str, name: str | None, env: str) -> ModelPort:
        if not name:
            return UnconfiguredModel(tier, f"Set {env} to use live mode.")
        try:
            entry = catalog.resolve(name)
        except ValueError as exc:
            return UnconfiguredModel(tier, f"{env}: {exc}.")
        return ports.get(entry, tier)

    conversation = ChoosableModel(
        catalog,
        ports,
        default=settings.primary_model,
        fallback=settings.fallback_model,
        choices=ModelChoices(db, clock) if db is not None else None,
    )
    if settings.background_model:
        background = fixed("background", settings.background_model, "ASSISTANT_BACKGROUND_MODEL")
    else:
        background = fixed("background", settings.primary_model, "ASSISTANT_PRIMARY_MODEL")
    models: dict[str, ModelPort] = {
        "conversation": conversation,
        "background": background,
        "light": fixed("light", settings.light_model, "ASSISTANT_LIGHT_MODEL")
        if settings.light_model
        else background,
        "grading": fixed("grading", settings.grading_model, "ASSISTANT_GRADING_MODEL")
        if settings.grading_model
        else background,
    }
    for policy_name, name in settings.policy_models.items():
        models[f"policy:{policy_name}"] = fixed(
            "background", name, f"ASSISTANT_POLICY_MODELS[{policy_name}]"
        )

    def gateway_entry(name: str | None) -> ModelEntry | None:
        if not name:
            return None
        try:
            entry = catalog.resolve(name)
        except ValueError:
            return None
        return entry if entry.provider in GATEWAY_PROVIDERS else None

    discussion = gateway_entry(settings.policy_models.get("study_coach_chat"))
    primary = gateway_entry(settings.primary_model)
    teacher_policy = "study_teacher"
    if (
        teacher_policy not in settings.policy_models
        and "study_requested_email" in settings.policy_models
    ):
        teacher_policy = "study_requested_email"
    teacher = gateway_entry(settings.policy_models.get(teacher_policy))
    light_defaults = (
        gateway_entry(settings.light_model),
        gateway_entry(settings.background_model),
    )

    def coach_model(policy_name: str, tier: str) -> ModelPort:
        override_name = teacher_policy if policy_name == "study_teacher" else policy_name
        fallback = models.get(f"policy:{override_name}", models[tier])
        preferred = (gateway_entry(settings.policy_models.get(override_name)),)
        if tier == "light":
            preferred += light_defaults

        def select() -> ModelPort:
            # Coach calls share the discussion gateway. A direct chat pick or fallback
            # must not send coaching context to a different provider.
            gateway = discussion or gateway_entry(conversation.chosen()) or primary or teacher
            if gateway is None:
                if catalog.gateway_url:
                    for name in (
                        settings.policy_models.get("study_coach_chat"), settings.primary_model,
                        settings.policy_models.get(teacher_policy), conversation.chosen(),
                    ):
                        if name in catalog.rejected:
                            return UnconfiguredModel(tier, f"{name}: {catalog.rejected[name]}.")
                    return UnconfiguredModel(
                        tier, "Select a configured gateway model for Study Coach.",
                    )
                return conversation.pinned() if fallback is conversation else fallback
            for entry in preferred:
                if entry is not None and entry.provider == gateway.provider:
                    return ports.get(entry, tier)
            return ports.get(gateway, tier)

        return _StudyCoachModel(select)

    for policy_name, tier in (
        ("study_coach_chat", "conversation"),
        ("study_teacher", "conversation"),
        ("study_reply_read", "light"),
        ("study_request_read", "light"),
        ("study_note_review", "light"),
        ("study_evening_grounding", "light"),
        ("study_message_filter", "light"),
        ("study_milestone_extract", "light"),
    ):
        models[f"policy:{policy_name}"] = coach_model(policy_name, tier)
    return models


def check_choice(catalog: Catalog, name: str) -> ModelEntry:
    """A model the owner may pick as the primary chat model, or a DomainError."""
    try:
        entry = catalog.resolve(name)
    except ValueError as exc:
        raise DomainError("invalid", f"Unknown model: {name}.") from exc
    reason = catalog.unavailable(entry)
    if reason:
        raise DomainError("model_unavailable", reason, details={"model": entry.id})
    return entry
