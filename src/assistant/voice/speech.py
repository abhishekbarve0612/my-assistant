"""Voice mode: push-to-talk (phase 1) and live voice mode (phase 2).

The owner speaks, a local speech-to-text model writes it down, the assistant answers as
usual, and a local text-to-speech model reads the answer aloud. Both run in a speech server
on the Mac that speaks OpenAI's audio API (`/v1/audio/speech` and
`/v1/audio/transcriptions`): mlx-audio's server (Kokoro and Whisper on Apple Silicon) or
Kokoro-FastAPI. Nothing is paid and no audio leaves the Mac. With no server, the app says
so, and the web app can fall back to the browser's own speech.

Live voice mode (phase 2) is a loop in the web app built on the same two calls: it listens,
sends a clip when the owner pauses, and speaks the reply sentence by sentence while it is
still being written. The only server-side parts are the turn's `spoken` flag (replies written
to be heard) and the owner's live settings.

Speech is not model work: it needs no budget and runs in demo mode too.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx2

from assistant.core.contracts import DomainError

# What a reply may hold before it is too long to read aloud in one go.
MAX_SPEAK_CHARS = 6_000
# A push-to-talk recording: minutes of speech, well under this.
MAX_AUDIO_BYTES = 25 * 1024 * 1024
AUDIO_TYPES = {"mp3": "audio/mpeg", "wav": "audio/wav", "opus": "audio/ogg", "aac": "audio/aac"}

# Kokoro-82M's voices, for servers that don't list their own. a/b: US/UK English, h: Hindi.
KOKORO_VOICES = (
    ("af_heart", "Heart (US English, female)"),
    ("af_bella", "Bella (US English, female)"),
    ("am_michael", "Michael (US English, male)"),
    ("bf_emma", "Emma (UK English, female)"),
    ("bm_george", "George (UK English, male)"),
    ("hf_alpha", "Alpha (Hindi, female)"),
    ("hf_beta", "Beta (Hindi, female)"),
    ("hm_omega", "Omega (Hindi, male)"),
    ("hm_psi", "Psi (Hindi, male)"),
)


@dataclass(frozen=True)
class SpeechConfig:
    url: str | None
    tts_model: str
    stt_model: str
    voice: str

    @classmethod
    def from_settings(cls, settings) -> SpeechConfig:
        url = settings.speech_url if settings.speech != "off" else None
        return cls(url, settings.tts_model, settings.stt_model, settings.tts_voice)


def speakable(text: str) -> str:
    """A reply as it should sound: no code, markup, links or citation marks."""
    # Track quote/list containers as well as the fence's character and length.
    lines = []
    fence = None
    list_indents = []
    previous_quotes = 0

    def unquote(line, count=float("inf")):
        quotes = 0
        while quotes < count:
            prefix = re.match(r"^ {0,3}>[ \t]?", line)
            if not prefix:
                break
            line = line[len(prefix[0]) :]
            quotes += 1
        return line, quotes

    for line in text.splitlines(keepends=True):
        if fence is not None:
            marker, quote_count, indent, inner_quotes, blank = fence
            body, quotes = unquote(line, quote_count)
            indentation = len(body) - len(body.lstrip(" "))
            content = body[indent:] if indentation >= indent else body
            content, nested_quotes = unquote(content, inner_quotes)
            if (
                quotes < quote_count
                or nested_quotes < inner_quotes
                or (body.strip() and indentation < indent and blank)
            ):
                fence = None
            else:
                fence = (marker, quote_count, indent, inner_quotes, not content.strip())
                closing = re.match(r"^ {0,3}(`{3,}|~{3,})([^\n]*)", content)
                if (
                    closing
                    and closing[1][0] == marker[0]
                    and len(closing[1]) >= len(marker)
                    and not closing[2].strip()
                ):
                    fence = None
                continue
        body, quotes = unquote(line)
        if quotes != previous_quotes:
            list_indents = []
        previous_quotes = quotes
        item = re.match(r"^( *)(?:[-+*]|\d+[.)])[ \t]+", body)
        indentation = len(body) - len(body.lstrip(" "))
        if body.strip():
            while list_indents and indentation < list_indents[-1]:
                list_indents.pop()
            if item:
                list_indents.append(len(item[0]))
        indent = list_indents[-1] if list_indents else 0
        content = body[len(item[0]) :] if item else body[indent:]
        content, inner_quotes = unquote(content)
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})([^\n]*)", content)
        if marker and not (marker[1][0] == "`" and "`" in marker[2]):
            fence = (marker[1], quotes, indent, inner_quotes, False)
        else:
            lines.append(line)
    text = "".join(lines)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)  # images
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # links keep their words
    text = re.sub(r"\[\^?\d+\]", "", text)  # citation marks
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__|\*|_|~~)(.+?)\1", r"\2", text)
    text = re.sub(r"^\s*\|?[-:| ]+\|?\s*$", "", text, flags=re.M)  # table rules
    text = text.replace("|", ", ")
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()


class SpeechServer:
    """The local OpenAI-compatible speech server."""

    def __init__(self, config: SpeechConfig, client: httpx2.AsyncClient | None = None) -> None:
        self.config = config
        self._client = client

    @property
    def configured(self) -> bool:
        return bool(self.config.url)

    def _http(self) -> httpx2.AsyncClient:
        if self._client is None:
            self._client = httpx2.AsyncClient(
                base_url=self.config.url.rstrip("/") + "/",
                # Models load on first use, which can take a while.
                timeout=httpx2.Timeout(120.0, connect=3.0),
            )
        return self._client

    def _require(self) -> None:
        if not self.configured:
            raise DomainError(
                "voice_not_configured",
                "No speech server is set up. Set ASSISTANT_SPEECH=local (see setup step 10),"
                " or use the browser's own voice.",
                details={"fallback": "browser"},
            )

    async def status(self) -> dict:
        """Whether the server answers, and its voices (Kokoro's list when it has none)."""
        if not self.configured:
            return {"configured": False, "reachable": False, "voices": [], "fallback": "browser"}
        voices = [{"id": v, "label": label} for v, label in KOKORO_VOICES]
        reachable = True
        try:
            response = await self._http().get(
                "audio/voices", params={"model": self.config.tts_model}
            )
            if response.status_code == 200:
                listed = _voice_ids(response.json())
                if listed:
                    labels = dict(KOKORO_VOICES)
                    voices = [{"id": v, "label": labels.get(v, v)} for v in listed]
        except httpx2.HTTPError:
            reachable = False
        except ValueError:
            pass
        return {
            "configured": True,
            "cache_key": hashlib.sha256(
                json.dumps([self.config.url, self.config.tts_model, self.config.voice]).encode()
            ).hexdigest(),
            "reachable": reachable,
            "voices": voices,
            "fallback": None if reachable else "browser",
        }

    async def speak(
        self, text: str, *, voice: str | None, speed: float, audio_format: str
    ) -> AsyncIterator[bytes]:
        """The audio for `text`, streamed as the server makes it."""
        self._require()
        body = {
            "model": self.config.tts_model,
            "input": text,
            "voice": voice or self.config.voice,
            "response_format": audio_format,
            "speed": speed,
        }
        client = self._http()
        try:
            request = client.build_request("POST", "audio/speech", json=body)
            response = await client.send(request, stream=True)
        except httpx2.HTTPError as exc:
            raise _unreachable() from exc
        if response.status_code >= 400:
            detail = (await response.aread())[:300].decode(errors="replace")
            await response.aclose()
            raise DomainError(
                "voice_failed",
                f"The speech server couldn't read this aloud ({response.status_code}).",
                details={"server": detail},
            )

        async def chunks() -> AsyncIterator[bytes]:
            try:
                async for chunk in response.aiter_bytes():
                    yield chunk
            finally:
                await response.aclose()

        return chunks()

    async def transcribe(
        self,
        audio: bytes,
        filename: str,
        content_type: str,
        language: str | None,
        *,
        prompt: str | None = None,
    ) -> str:
        self._require()
        data = {"model": self.config.stt_model, "response_format": "json"}
        if language:
            data["language"] = language
        if prompt and prompt.strip():
            data["prompt"] = prompt.strip()
        try:
            response = await self._http().post(
                "audio/transcriptions",
                data=data,
                files={"file": (filename, audio, content_type)},
            )
        except httpx2.HTTPError as exc:
            raise _unreachable() from exc
        if response.status_code >= 400:
            raise DomainError(
                "voice_failed",
                f"The speech server couldn't write this down ({response.status_code}).",
                details={"server": response.text[:300]},
            )
        try:
            payload = response.json()
        except ValueError:
            return response.text.strip()
        return str(payload.get("text", "")).strip() if isinstance(payload, dict) else ""


def _voice_ids(payload) -> list[str]:
    items = payload.get("voices", payload.get("data", [])) if isinstance(payload, dict) else payload
    ids = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, str):
            ids.append(item)
        elif isinstance(item, dict) and isinstance(item.get("id") or item.get("name"), str):
            ids.append(item.get("id") or item.get("name"))
    return ids


def _unreachable() -> DomainError:
    return DomainError(
        "voice_unavailable",
        "The speech server isn't running. Start it (setup step 10), or use the browser's voice.",
        details={"fallback": "browser"},
    )
