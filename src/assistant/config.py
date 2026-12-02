"""Runtime settings, read from environment variables prefixed with ASSISTANT_."""

import json
import os
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AliasChoices, Field, PrivateAttr, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ASSISTANT_", env_file=".env", extra="ignore", populate_by_name=True
    )

    # Where the database, blobs, and backups live. Never inside a source folder.
    data_dir: Path = Path("data")
    # "demo" needs no credentials and makes no paid calls. "live" sends model work to the
    # configured provider, and only within a positive daily budget.
    provider_mode: Literal["demo", "live"] = "demo"
    companion_learning_enabled: bool = False
    companion_visual_enabled: bool = False
    companion_personal_enabled: bool = False

    @model_validator(mode="after")
    def companion_dependencies(self):
        if self.companion_visual_enabled and not self.companion_learning_enabled:
            raise ValueError("Visual companion features require learning companion features.")
        return self

    # Running on a cloud host (Render sets RENDER=true) rather than the owner's Mac. Parts that
    # only exist on the Mac (Tailscale phone access, the local speech server, local search
    # and reranker servers, Ollama embeddings, iCloud backups) are switched off there, and
    # the public host name is used for sign-in callbacks and push.
    cloud: bool = Field(
        default_factory=lambda: bool(os.getenv("RENDER")),
        validation_alias=AliasChoices("ASSISTANT_CLOUD"),
    )
    # Set on a cloud host: what was switched off at start, for the log.
    _cloud_switched_off: list[str] = PrivateAttr(default_factory=list)

    # The owner's IANA timezone: daily plans, reminders, and daily budgets use its dates.
    timezone: str = "Asia/Kolkata"
    # V1 runs on the owner's Mac. Loopback needs no passphrase; any other address turns
    # on passphrase login (see identity). Defaults to 0.0.0.0 in cloud environments like Render.
    bind_host: str = Field(
        default_factory=lambda: "0.0.0.0" if os.getenv("RENDER") else "127.0.0.1",
        validation_alias=AliasChoices("ASSISTANT_BIND_HOST", "BIND_HOST", "HOST"),
    )
    port: int = Field(
        default=8000,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("ASSISTANT_PORT", "PORT"),
    )
    # Owner passphrase used to automatically initialise owner credentials on cloud deployments.
    owner_passphrase: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_OWNER_PASSPHRASE", "OWNER_PASSPHRASE"),
    )
    # Host names the API answers to. Requests with another Host header are refused, and a
    # mutation's Origin must name one of these hosts.
    allowed_hosts: list[str] = Field(default_factory=lambda: ["127.0.0.1", "localhost"])
    # The phone's way in (V2): the Mac's Tailscale name that `tailscale serve` answers on, for
    # example "my-mac.tail1234.ts.net". Requests for it always need the owner's passphrase,
    # even though the app itself stays on loopback.
    phone_host: str | None = None
    # Who push services can contact about this sender (the VAPID "sub" claim): a mailto: or
    # https: address. Defaults to the phone host's https address.
    push_contact: str | None = None
    # Nightly backups (lifecycle/nightly.py): once a day at or after this local hour, into
    # this folder (default <data_dir>/backups; an iCloud Drive folder keeps a copy off the
    # Mac), keeping the newest `backup_keep`. "off" as the folder turns them off.
    backup_dir: str | None = None
    backup_hour: int = Field(default=3, ge=0, le=23)
    backup_keep: int = Field(default=14, ge=1, le=365)
    # The built web app (`npm run build` in web/). Served at / when the folder exists.
    web_dist: Path = Path("web/dist")
    # Project tasks (practice/): where starter folders are made, one per task he takes. The
    # catalogue of practice codebases ships in the repo; another folder can replace it.
    practice_dir: Path = Path("~/practice")
    practice_catalog: Path | None = None
    # Models (agent/catalog.py): each names a catalog id ("claude-sonnet",
    # "ollama-qwen3-8b") or a raw "provider:model" spec. Three tiers: conversation (chat,
    # tutoring, coaching, study guides, reviews), background (preparation, exercises,
    # imports) and light (small structured jobs: bookmarks, recall questions, misconception
    # checks). Unset in demo mode.
    # The primary (conversation) model until the owner picks one in the app; with neither,
    # the first available free model. ASSISTANT_CONVERSATION_MODEL is the older name.
    primary_model: str | None = None
    # The older name for the primary model, still read when ASSISTANT_PRIMARY_MODEL is unset.
    conversation_model: str | None = None
    # With no background model, background work uses the primary model; with no light
    # model, the light tier uses the background model.
    background_model: str | None = None
    light_model: str | None = None
    # In-session grading (drills, mock interviews): a fast, cheap model that marks an answer
    # against the source. Defaults to the background model.
    grading_model: str | None = None
    # Used once, in place of the primary, when the primary can't be reached right now
    # (Ollama stopped, a model not pulled, a key missing). The reply says so.
    fallback_model: str | None = None
    # Per-policy models, as one-line JSON: {"recall": "ollama-qwen3-8b"}. Policies are the
    # names in agent/policies.py; chat roles always use the primary model.
    policy_models: Annotated[dict[str, str], NoDecode] = Field(default_factory=dict)
    # Adjusts the built-in model list (one-line JSON array; see agent/catalog.py).
    models: str | None = None
    # The local Ollama server.
    ollama_url: str = "http://127.0.0.1:11434"
    # The context window local models get, in tokens. Ollama's own default is about 2,000,
    # which cuts most of a prompt; the window grows in steps up to the ceiling when one
    # request needs more. A bigger window uses more memory.
    ollama_num_ctx: int = 8192
    ollama_max_ctx: int = 16384
    # How long a local model stays loaded after its last call.
    ollama_keep_alive: str = "30m"
    # The generic Chat Completions gateway uses its own endpoint and credential.
    gateway_url: str | None = Field(
        default=None, validation_alias=AliasChoices("ASSISTANT_GATEWAY_URL", "ASSISTANT_BASE_URL"),
    )
    oxyy_url: str = "https://api.oxyy.ai/v1"
    # Telegram: a bot token from @BotFather. The app then chats and sends reminders there.
    telegram_bot_token: SecretStr | None = None
    # Search by meaning: an Ollama embedding model (`ollama pull nomic-embed-text`), or "off".
    # Without it, or with Ollama stopped, search is keyword search alone.
    embeddings_model: str = "nomic-embed-text"
    # An optional local reranker server (retrieval/rerank.py), e.g. http://127.0.0.1:8012.
    reranker_url: str | None = None
    # DSA practice: fetch LeetCode problems the owner opens ("off" leaves paste, capture and
    # memory), at most this many requests a day.
    leetcode: Literal["on", "off"] = "on"
    leetcode_daily_limit: int = 30
    # Voice mode: a local speech server with OpenAI's audio API (mlx-audio or
    # Kokoro-FastAPI). "off" leaves read-aloud to the browser's own voice.
    speech: Literal["off", "local"] = "off"
    speech_url: str = "http://127.0.0.1:8880/v1"
    tts_model: str = "mlx-community/Kokoro-82M-bf16"
    tts_voice: str = "af_heart"
    stt_model: str = "mlx-community/whisper-large-v3-turbo-asr-fp16"
    anthropic_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"),
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_OPENAI_API_KEY", "OPENAI_API_KEY"),
    )
    gemini_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_GEMINI_API_KEY", "GEMINI_API_KEY"),
    )
    groq_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_GROQ_API_KEY", "GROQ_API_KEY"),
    )
    openrouter_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"),
    )
    gateway_api_key: SecretStr | None = None
    oxyy_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_OXYY_API_KEY", "OXYY_API_KEY"),
    )

    # Brave Search, for research on models without provider search (V4 task I). Its price
    # per search is set in Settings; with no key or no price, Brave research stays off.
    brave_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_BRAVE_API_KEY", "BRAVE_API_KEY"),
    )

    # Free and cheap search beside Brave. SearXNG runs on the Mac (its address, e.g.
    # http://127.0.0.1:8888); Tavily has a free monthly allowance and needs a key.
    searxng_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_SEARXNG_URL", "SEARXNG_URL"),
    )
    tavily_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ASSISTANT_TAVILY_API_KEY", "TAVILY_API_KEY"),
    )

    # Google Calendar delivery. The OAuth client file comes from the owner's Google Cloud
    # project ("Desktop app" or "Web application" client); without it, calendar connect
    # explains what is missing. The redirect must match one registered for that client.
    google_client_secrets_file: Path | None = None
    google_redirect_uri: str = "http://127.0.0.1:8000/api/v1/calendar/callback"
    # Gmail (V4 task J) signs in with the same client, so register this redirect too.
    google_mail_redirect_uri: str = "http://127.0.0.1:8000/api/v1/mail/callback"
    # Study Coach has a separate Google connection for its own notes and replies.
    google_study_mail_redirect_uri: str = (
        "http://127.0.0.1:8000/api/v1/study-coach/email/callback"
    )

    @field_validator(
        "primary_model", "conversation_model", "background_model", "light_model", "grading_model",
        "fallback_model", "models",
        "anthropic_api_key", "openai_api_key", "gemini_api_key", "groq_api_key",
        "openrouter_api_key", "gateway_url", "gateway_api_key", "oxyy_api_key",
        "brave_api_key", "searxng_url", "tavily_api_key",
        "backup_dir", "owner_passphrase",
        mode="before",
    )  # fmt: skip
    @classmethod
    def _blank_is_unset(cls, value):
        # .env.example lists keys as KEY= ; an empty value means "not set".
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def _parse_allowed_hosts(cls, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return ["127.0.0.1", "localhost"]
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                try:
                    return json.loads(value)
                except Exception:
                    pass
            return [h.strip() for h in value.split(",") if h.strip()]
        return value

    @field_validator("policy_models", mode="before")
    @classmethod
    def _json_map(cls, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return {}
        return json.loads(value) if isinstance(value, str) else value

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone: {value}") from exc
        return value

    @field_validator("phone_host")
    @classmethod
    def _plain_host(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        host = value.strip().lower().rstrip(".")
        if "/" in host or ":" in host:
            raise ValueError("phone_host is a host name only, without scheme or port")
        return host

    @model_validator(mode="after")
    def _older_model_name(self) -> "Settings":
        if not self.primary_model and self.conversation_model:
            self.primary_model = self.conversation_model
        return self

    @model_validator(mode="after")
    def _phone_host_is_allowed(self) -> "Settings":
        if self.cloud:
            self._switch_off_local_only()
        if self.phone_host and self.phone_host not in self.allowed_hosts:
            self.allowed_hosts = [*self.allowed_hosts, self.phone_host]
        render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME")
        if render_host and render_host not in self.allowed_hosts:
            self.allowed_hosts = [*self.allowed_hosts, render_host]
        return self

    def _switch_off_local_only(self) -> None:
        """On a cloud host, drop settings that point at the owner's Mac instead of failing
        on them later. Each one dropped is named in cloud_switched_off."""
        off = []
        # Render routes traffic to $PORT on a public interface; a value copied from the
        # Mac's .env (127.0.0.1, port 8000) would leave the service unreachable.
        if os.getenv("PORT", "").isdigit():
            self.port = int(os.environ["PORT"])
        if self.is_loopback:
            self.bind_host = "0.0.0.0"
        if self.phone_host:
            off.append(f"phone access through {self.phone_host} (Tailscale is on the Mac)")
            self.phone_host = None
        if self.speech != "off" and _is_local_url(self.speech_url):
            off.append("local speech server (read-aloud uses the browser's voice)")
            self.speech = "off"
        if self.embeddings_model != "off" and _is_local_url(self.ollama_url):
            off.append("search by meaning (Ollama embeddings); keyword search stays")
            self.embeddings_model = "off"
        if self.searxng_url and _is_local_url(self.searxng_url):
            off.append("SearXNG search (use Tavily or Brave keys)")
            self.searxng_url = None
        if self.reranker_url and _is_local_url(self.reranker_url):
            off.append("local reranker")
            self.reranker_url = None
        if self.backup_dir and self.backup_dir != "off":
            folder = self.backup_dir
            if folder.startswith(("~", "/Users/")) or "Mobile Documents" in folder:
                off.append(f"backups to {folder} (backups go to <data dir>/backups)")
                self.backup_dir = None
        host = self.public_host
        if host:
            for name, path in (
                ("google_redirect_uri", "calendar"),
                ("google_mail_redirect_uri", "mail"),
                ("google_study_mail_redirect_uri", "study-coach/email"),
            ):
                if _is_local_url(getattr(self, name)):
                    setattr(self, name, f"https://{host}/api/v1/{path}/callback")
        self._cloud_switched_off = off

    @property
    def cloud_switched_off(self) -> list[str]:
        return list(self._cloud_switched_off)

    @property
    def public_host(self) -> str | None:
        """The host name the app is reached on from outside: the Tailscale name on the Mac,
        the Render address on Render."""
        return self.phone_host or os.getenv("RENDER_EXTERNAL_HOSTNAME") or None

    @property
    def is_loopback(self) -> bool:
        return self.bind_host in {"127.0.0.1", "::1", "localhost"}


def _is_local_url(value: str | None) -> bool:
    """An address on this machine, which on a cloud host is not the owner's Mac."""
    if not value:
        return False
    from urllib.parse import urlsplit

    try:
        host = urlsplit(value).hostname or ""
    except ValueError:
        return False
    return host in {"127.0.0.1", "localhost", "::1", "0.0.0.0"} or host.endswith(".ts.net")
