"""The models the assistant can use, and which of them can be reached right now.

Each entry has a stable id (what settings and the API name), a label, a tier (free or
premium), its provider and the provider's model name. Free models cost nothing against the
budget: local Ollama models and providers' free tiers. Premium models are priced, and a
paid model with no known price is refused in live mode (usage/pricing.py), so the daily
limit always holds.

The built-in list is adjusted with ASSISTANT_MODELS, a one-line JSON array, by id: a
known id changes only the fields given, `"enabled": false` removes it, and a new id adds a
model (id, label, tier, provider and model required). Anything that doesn't parse leaves
the list as it is, so one typo never takes models away.

Wherever a model is named (settings, stages, the API), a catalog id or a raw
"provider:model" spec such as "ollama:llama3.1:8b" works; a bare name is a Claude model.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field, replace
from typing import Literal

import httpx2

from chatty.pricing import Rate, set_extra_rates
from chatty.providers.catalog import PROVIDERS, is_free, parse

log = logging.getLogger(__name__)

Tier = Literal["free", "premium"]
GATEWAY_PROVIDERS = frozenset({"oxyy", "gateway"})
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"


@dataclass(frozen=True)
class Price:
    """List price in USD per million tokens."""

    input: float
    output: float
    cached_input: float | None = None

    def rate(self) -> Rate:
        cached = self.input if self.cached_input is None else self.cached_input
        return Rate(self.input, self.input, cached, self.output)


@dataclass(frozen=True)
class ModelEntry:
    id: str
    label: str
    tier: Tier
    provider: str
    # The provider's own model name.
    model: str
    # Takes tool calls. A model without them still chats, with no tools.
    tools: bool = True
    # Honours a strict JSON schema; otherwise it is asked for a JSON object.
    schema: bool = True
    # Extra request fields for OpenAI-compatible providers, e.g. {"reasoning_effort": "low"}.
    extra: dict = field(default_factory=dict)
    price: Price | None = None

    @property
    def free(self) -> bool:
        return self.tier == "free"

    @property
    def local(self) -> bool:
        return self.provider == "ollama"

    @property
    def usage_name(self) -> str:
        """The name usage, prices and traces know it by: Claude models keep their bare name."""
        return self.model if self.provider == "anthropic" else f"{self.provider}:{self.model}"


# Provider model names change often: adjust them with ASSISTANT_MODELS rather than here.
# Cloud names were checked against Unbound's list (19 October 2026); OpenAI prices are list
# prices as of 23 October 2026.
BUILTIN: tuple[ModelEntry, ...] = (
    ModelEntry("ollama-qwen3-8b", "Qwen3 8B (local)", "free", "ollama", "qwen3:8b"),
    ModelEntry("ollama-qwen3-4b", "Qwen3 4B (local)", "free", "ollama", "qwen3:4b"),
    ModelEntry("gemini-flash-lite", "Gemini Flash-Lite", "free", "gemini", "gemini-3.5-flash-lite"),
    ModelEntry(
        "groq-gpt-oss",
        "GPT-OSS 120B (Groq)",
        "free",
        "groq",
        "openai/gpt-oss-120b",
        extra={"reasoning_effort": "low"},
    ),
    ModelEntry(
        "groq-qwen", "Qwen 3.8 27B (Groq)", "free", "groq", "qwen/qwen3.8-27b", schema=False
    ),
    ModelEntry(
        "openrouter-gemma",
        "Gemma 4 31B (OpenRouter)",
        "free",
        "openrouter",
        "google/gemma-4-31b-it:free",
        tools=False,
        schema=False,
    ),
    ModelEntry("claude-haiku", "Claude Haiku", "premium", "anthropic", "claude-haiku-5-5"),
    ModelEntry("claude-sonnet", "Claude Sonnet", "premium", "anthropic", "claude-sonnet-5-5"),
    ModelEntry(
        "gpt-6-luna",
        "GPT-6 Luna",
        "premium",
        "openai",
        "gpt-6-luna",
        price=Price(0.10, 0.50, 0.01),
    ),
    ModelEntry(
        "gpt-5-nano",
        "GPT-5 Nano",
        "premium",
        "openai",
        "gpt-5-nano",
        extra={"reasoning_effort": "low"},
        price=Price(0.05, 0.40, 0.005),
    ),
)


def _price(value) -> Price | None:
    if value is None:
        return None
    if isinstance(value, Price):
        return value
    if not isinstance(value, dict):
        raise ValueError("price must be an object")
    numbers = {k: value.get(k) for k in ("input", "output", "cached_input")}
    for key, number in numbers.items():
        if number is not None and (not isinstance(number, int | float) or number < 0):
            raise ValueError(f"price.{key} must be a nonnegative number")
    if numbers["input"] is None or numbers["output"] is None:
        raise ValueError("price needs input and output")
    return Price(float(numbers["input"]), float(numbers["output"]), numbers["cached_input"])


def _complete(fields: dict) -> ModelEntry:
    for key in ("id", "label", "model"):
        if not isinstance(value := fields.get(key), str) or not value.strip():
            raise ValueError(f"{key} must be a non-empty string")
    if fields.get("tier") not in ("free", "premium"):
        raise ValueError("tier must be free or premium")
    provider = fields.get("provider")
    if not isinstance(provider, str) or provider not in PROVIDERS:
        raise ValueError("provider is not recognized")
    try:
        extra = dict(fields.get("extra") or {})
    except (TypeError, ValueError) as exc:
        raise ValueError("extra must be an object") from exc
    price = _price(fields.get("price"))
    if provider in GATEWAY_PROVIDERS and fields["tier"] == "free" and (
        price is None or price.input != 0 or price.output != 0
        or price.cached_input not in (None, 0)
    ):
        raise ValueError("a free gateway model requires explicit zero pricing")
    return ModelEntry(
        id=fields["id"],
        label=fields["label"],
        tier=fields["tier"],
        provider=provider,
        model=fields["model"],
        tools=bool(fields.get("tools", True)),
        schema=bool(fields.get("schema", True)),
        extra=extra,
        price=price,
    )


def parse_models(
    raw: str | None, base: tuple[ModelEntry, ...] = BUILTIN, *,
    rejected: dict[str, str] | None = None,
) -> list[ModelEntry]:
    """Applies an ASSISTANT_MODELS adjustment to the built-in list (see the module doc)."""
    if not raw or not raw.strip():
        return list(base)
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        log.warning("ASSISTANT_MODELS is not valid JSON; using the built-in models")
        return list(base)
    if not isinstance(items, list):
        log.warning("ASSISTANT_MODELS must be a JSON array; using the built-in models")
        return list(base)
    by_id = {e.id: e for e in base}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        if item.get("enabled") is False:
            by_id.pop(item["id"], None)
            if rejected is not None:
                rejected[item["id"]] = "the entry is disabled"
            continue
        if item.get("provider") == "codeify":
            item = {**item, "provider": "gateway"}
        known = by_id.get(item["id"])
        fields = dict(known.__dict__) if known else {}
        target_provider = item.get("provider", known.provider if known else None)
        if known and target_provider in GATEWAY_PROVIDERS and (
            known.provider != target_provider or item.get("model", known.model) != known.model
        ):
            # A different gateway model must not inherit prices or free-tier status.
            fields.update(tier="premium", price=None)
        fields.update({k: v for k, v in item.items() if k != "enabled"})
        try:
            entry = _complete(fields)
        except ValueError as exc:
            log.warning("ignoring ASSISTANT_MODELS entry %r: %s", item["id"], exc)
            if rejected is not None and item["id"] not in by_id:
                rejected[item["id"]] = str(exc)
            continue
        if rejected is not None:
            rejected.pop(entry.id, None)
        by_id[entry.id] = entry
    return list(by_id.values())


class OllamaProbe:
    """Whether the local Ollama server answers, and which models it has pulled. Cached
    briefly, with a short timeout, since it is asked before calls."""

    TTL_SECONDS = 15.0

    def __init__(self, url: str, client: httpx2.Client | None = None) -> None:
        self.url = url.rstrip("/")
        self._client = client
        self._checked = -1e9
        self._models: frozenset[str] | None = None

    def models(self) -> frozenset[str] | None:
        """Pulled model names, or None when the server can't be reached."""
        now = time.monotonic()
        if now - self._checked < self.TTL_SECONDS:
            return self._models
        self._checked = now
        try:
            client = self._client or httpx2.Client(timeout=httpx2.Timeout(0.5))
            response = client.get(f"{self.url}/api/tags")
            response.raise_for_status()
            names = set()
            for item in response.json().get("models") or []:
                name = item.get("name") or item.get("model") or ""
                names.add(name)
                if name.endswith(":latest"):
                    names.add(name.removesuffix(":latest"))
            self._models = frozenset(names)
        except (httpx2.HTTPError, ValueError):
            self._models = None
        return self._models


@dataclass
class Catalog:
    entries: list[ModelEntry]
    keys: dict[str, str | None]
    ollama_url: str = DEFAULT_OLLAMA_URL
    probe: OllamaProbe | None = None
    oxyy_url: str = "https://api.oxyy.ai/v1"
    ollama_num_ctx: int = 8192
    ollama_max_ctx: int = 16384
    ollama_keep_alive: str = "30m"
    gateway_url: str | None = None
    rejected: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.probe is None:
            self.probe = OllamaProbe(self.ollama_url)
        set_extra_rates(
            {e.usage_name: e.price.rate() for e in self.entries if e.price and not e.free}
        )

    @classmethod
    def from_settings(cls, settings) -> Catalog:
        def secret(value) -> str | None:
            return value.get_secret_value() if value is not None else None

        keys = {
            "anthropic": secret(settings.anthropic_api_key),
            "openai": secret(settings.openai_api_key),
            "gemini": secret(settings.gemini_api_key),
            "groq": secret(settings.groq_api_key),
            "openrouter": secret(settings.openrouter_api_key),
            "gateway": secret(settings.gateway_api_key),
            "oxyy": secret(settings.oxyy_api_key),
            "ollama": None,
        }
        rejected: dict[str, str] = {}
        return cls(
            parse_models(settings.models, rejected=rejected),
            keys,
            settings.ollama_url,
            gateway_url=settings.gateway_url,
            oxyy_url=settings.oxyy_url,
            ollama_num_ctx=settings.ollama_num_ctx,
            ollama_max_ctx=settings.ollama_max_ctx,
            ollama_keep_alive=settings.ollama_keep_alive,
            rejected=rejected,
        )

    def get(self, id_: str) -> ModelEntry | None:
        return next((e for e in self.entries if e.id == id_), None)

    def resolve(self, name: str) -> ModelEntry:
        """A catalog id, or a raw "provider:model" spec. Raises ValueError for neither."""
        name = name.strip()
        found = self.get(name)
        if found is not None:
            return found
        if name in self.rejected:
            raise ValueError(f"{name}: {self.rejected[name]}")
        if name.startswith("codeify:"):
            name = f"gateway:{name.removeprefix('codeify:')}"
        # A raw spec for a model the catalog already lists resolves to that entry.
        spec = parse(name)
        for entry in self.entries:
            if entry.provider == spec.provider and entry.model == spec.model:
                return entry
        free = spec.provider == "ollama" or is_free(spec)
        return ModelEntry(
            id=name, label=name, tier="free" if free else "premium",
            provider=spec.provider, model=spec.model,
        )  # fmt: skip

    def base_url(self, entry: ModelEntry) -> str | None:
        if entry.provider == "ollama":
            return self.ollama_url.rstrip("/")
        if entry.provider == "oxyy":
            return self.oxyy_url
        if entry.provider == "gateway":
            return self.gateway_url
        return PROVIDERS[entry.provider].base_url

    def unavailable(self, entry: ModelEntry) -> str | None:
        """Why the model can't be used right now, or None when it can."""
        if entry.provider == "ollama":
            pulled = self.probe.models()
            if pulled is None:
                return f"Ollama isn't running at {self.ollama_url}."
            if entry.model not in pulled:
                return f"Ollama doesn't have {entry.model}: run `ollama pull {entry.model}`."
            return None
        if not self.keys.get(entry.provider):
            key = KEY_NAMES[entry.provider]
            return f"Set {key} in .env to use {entry.label}."
        if entry.provider == "gateway" and not self.gateway_url:
            return f"Set ASSISTANT_GATEWAY_URL in .env to use {entry.label}."
        return None

    def first_available(self, *, free_only: bool = False) -> ModelEntry | None:
        for entry in self.entries:
            if (entry.free or not free_only) and entry.tools and not self.unavailable(entry):
                return entry
        return None

    def describe(self, entry: ModelEntry) -> dict:
        reason = self.unavailable(entry)
        price = None
        if entry.free:
            price = {"input_usd_per_mtok": "0", "output_usd_per_mtok": "0"}
        else:
            from chatty.pricing import rate_for

            rate = rate_for(entry.usage_name, 0)
            if rate is not None:
                price = {
                    "input_usd_per_mtok": str(rate.input),
                    "output_usd_per_mtok": str(rate.output),
                }
        return {
            "id": entry.id,
            "label": entry.label,
            "tier": entry.tier,
            "provider": entry.provider,
            "provider_name": PROVIDERS[entry.provider].name,
            "local": entry.local,
            "tools": entry.tools,
            "available": reason is None,
            "unavailable_reason": reason,
            # None: a paid model with no known price, refused in live mode until given one.
            "price": price,
        }

    def with_entry(self, entry: ModelEntry) -> Catalog:
        """A copy with one more (or replaced) entry; for tests."""
        entries = [e for e in self.entries if e.id != entry.id] + [entry]
        return replace(self, entries=entries)


KEY_NAMES = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "gateway": "ASSISTANT_GATEWAY_API_KEY",
    "oxyy": "OXYY_API_KEY",
    "ollama": "ASSISTANT_OLLAMA_URL",
}
