"""Voice mode for the web app: read a reply aloud, write down what the owner said, and the
owner's voice settings, including live voice mode's. Audio goes to and from the local speech
server only."""

from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.voice.settings import VoiceSettings
from assistant.voice.speech import (
    AUDIO_TYPES,
    MAX_AUDIO_BYTES,
    MAX_SPEAK_CHARS,
    SpeechServer,
    speakable,
)

router = APIRouter()


class Speak(BaseModel):
    text: str = Field(min_length=1)
    # Defaults come from the owner's voice settings.
    voice: str | None = Field(default=None, max_length=100)
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    format: Literal["mp3", "wav", "opus", "aac"] = "mp3"


class PutVoiceSettings(BaseModel):
    enabled: bool | None = None
    voice: str | None = Field(default=None, max_length=100)
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    # Read new replies aloud as they are written, without pressing play.
    auto_read: bool | None = None
    # An ISO 639-1 hint for speech to text ("en", "hi"); null lets the model detect it.
    language: str | None = Field(default=None, max_length=8)
    # Live voice mode (see VoiceSettings.DEFAULTS).
    live_pause_ms: int | None = Field(default=None, ge=600, le=5_000)
    live_idle_seconds: int | None = Field(default=None, ge=10, le=600)
    live_interview_idle_seconds: int | None = Field(default=None, ge=10, le=900)
    live_interrupt: bool | None = None
    live_mode: Literal["rich", "conversational"] | None = None


def _server(request: Request) -> SpeechServer:
    return request.app.state.services.speech


def _settings(request: Request) -> VoiceSettings:
    return request.app.state.services.voice_settings


@router.get("/voice")
async def voice_status(ctx: Owner, request: Request) -> dict:
    """The speech server's state and voices, and the owner's settings. `fallback: "browser"`
    means the web app should use the browser's own speech instead."""
    return {"server": await _server(request).status(), "settings": _settings(request).get(ctx)}


@router.put("/settings/voice")
def put_voice_settings(body: PutVoiceSettings, ctx: Owner, request: Request) -> dict:
    changes = body.model_dump(exclude_unset=True)
    # Only nullable fields may be cleared; a null elsewhere means "leave it".
    changes = {k: v for k, v in changes.items() if v is not None or k in ("voice", "language")}
    return _settings(request).update(ctx, changes)


@router.post("/voice/speak")
async def speak(body: Speak, ctx: Owner, request: Request) -> StreamingResponse:
    text = speakable(body.text)
    if not text:
        raise DomainError("invalid", "There is nothing to read aloud.")
    if len(text) > MAX_SPEAK_CHARS:
        raise DomainError(
            "too_large", f"Read aloud takes at most {MAX_SPEAK_CHARS} characters at a time."
        )
    prefs = _settings(request).get(ctx)
    audio = await _server(request).speak(
        text,
        voice=body.voice or prefs["voice"],
        speed=body.speed or prefs["speed"],
        audio_format=body.format,
    )
    return StreamingResponse(audio, media_type=AUDIO_TYPES[body.format])


@router.post("/voice/transcribe")
async def transcribe(
    ctx: Owner,
    request: Request,
    audio: Annotated[UploadFile, File()],
    language: Annotated[str | None, Form(max_length=8)] = None,
    # Words the speech may contain (the topic, the last reply's terms), for servers that
    # take a vocabulary prompt. Live voice mode sends it; servers without one ignore it.
    prompt: Annotated[str | None, Form(max_length=600)] = None,
) -> dict:
    """What the owner said, as text, for the web app to put in the message box (or, in live
    voice mode, to send as the owner's turn)."""
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise DomainError("too_large", "That recording is too long.")
    if not data:
        raise DomainError("invalid", "The recording is empty.")
    lang = language or _settings(request).get(ctx)["language"]
    text = await _server(request).transcribe(
        data,
        audio.filename or "speech.webm",
        audio.content_type or "application/octet-stream",
        lang,
        prompt=prompt,
    )
    return {"text": text}
