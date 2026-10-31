"""Live voice mode (voice phase 2): spoken turns are answered to be heard, the owner's live
settings, and interview feedback that knows an answer was spoken."""

import asyncio

import httpx2
from fastapi.testclient import TestClient

from assistant.agent.loop import agent_runner
from assistant.agent.prompts import spoken_text
from assistant.agent.tools import ToolRegistry
from assistant.app import create_app
from assistant.config import Settings
from assistant.voice.speech import SpeechConfig, SpeechServer
from model_fakes import DONE, GatedModel, finished, make_service, make_thread, text

HEADERS = {"X-Assistant-Request": "1"}


def app_for(tmp_path, clock):
    return create_app(
        Settings(_env_file=None, data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock
    )


async def _reply(db, clock, owner, *, spoken: bool):
    model = GatedModel([text("Sure."), DONE])
    service = make_service(db, clock, model, runner=agent_runner(ToolRegistry([])))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "what is a hash nap", "r1", spoken=spoken)["turn_id"]
    await asyncio.wait_for(finished(service, turn_id), 10)
    with db.read() as conn:
        flag = conn.execute("SELECT spoken FROM turns WHERE id = ?", (turn_id,)).fetchone()[0]
    return model.requests[0], flag


async def test_a_spoken_turn_asks_for_a_reply_written_to_be_heard(db, clock, owner):
    request, flag = await _reply(db, clock, owner, spoken=True)
    assert flag == 1
    volatile = request.system_text("volatile")
    assert "read aloud" in volatile and "speech-to-text" in volatile
    assert "visual display" in volatile
    # The stable, cached layer is the same as a typed turn's.
    assert spoken_text("study") not in request.system_text("stable")


async def test_spoken_turn_with_conversational_mode(db, clock, owner):
    from assistant.voice.settings import VoiceSettings

    VoiceSettings(db, clock).update(owner, {"live_mode": "conversational"})
    request, _ = await _reply(db, clock, owner, spoken=True)
    volatile = request.system_text("volatile")
    assert "visual display" not in volatile
    assert "No code unless they ask for it" in volatile


async def test_a_typed_turn_is_unchanged(db, clock, owner):
    request, flag = await _reply(db, clock, owner, spoken=False)
    assert flag == 0
    assert "speech-to-text" not in request.system_text("volatile")


def test_the_interviewer_gets_its_own_spoken_guidance():
    assert "interview" in spoken_text("interviewer").lower()
    assert spoken_text("interviewer") != spoken_text("tutor")


def test_live_settings_have_defaults_and_bounds(tmp_path, clock):
    with TestClient(app_for(tmp_path, clock)) as client:
        settings = client.get("/api/v1/voice").json()["settings"]
        assert settings["live_pause_ms"] == 1400
        assert settings["live_idle_seconds"] == 35
        assert settings["live_interview_idle_seconds"] == 90
        assert settings["live_interrupt"] is True
        assert settings["live_mode"] == "rich"
        changed = client.put(
            "/api/v1/settings/voice",
            json={"live_idle_seconds": 40, "live_interrupt": False, "live_mode": "conversational"},
            headers=HEADERS,
        ).json()
        assert changed["live_idle_seconds"] == 40 and changed["live_interrupt"] is False
        assert changed["live_mode"] == "conversational"
        assert changed["live_pause_ms"] == 1400
        again = client.put("/api/v1/settings/voice", json={"speed": 1.1}, headers=HEADERS).json()
        assert again["live_idle_seconds"] == 40
        assert again["live_mode"] == "conversational"
        bad_mode = client.put(
            "/api/v1/settings/voice", json={"live_mode": "invalid_mode"}, headers=HEADERS
        )
        assert bad_mode.status_code == 422
        too_short = client.put(
            "/api/v1/settings/voice", json={"live_pause_ms": 100}, headers=HEADERS
        )
        assert too_short.status_code == 422
        # A null for a setting that can't be empty leaves it as it was.
        kept = client.put("/api/v1/settings/voice", json={"speed": None}, headers=HEADERS)
        assert kept.json()["speed"] == 1.1


def test_transcribe_passes_a_vocabulary_prompt(tmp_path, clock):
    seen = {}

    def handler(request):
        seen["body"] = request.content
        return httpx2.Response(200, json={"text": "HashMap resizing"})

    app = app_for(tmp_path, clock)
    app.state.services.speech = SpeechServer(
        SpeechConfig("http://speech/v1", "kokoro", "whisper", "af_heart"),
        client=httpx2.AsyncClient(
            base_url="http://speech/v1/", transport=httpx2.MockTransport(handler)
        ),
    )
    with TestClient(app) as client:
        result = client.post(
            "/api/v1/voice/transcribe",
            files={"audio": ("clip.wav", b"RIFFaudio", "audio/wav")},
            data={"prompt": "HashMap, ConcurrentHashMap"},
            headers=HEADERS,
        )
    assert result.json() == {"text": "HashMap resizing"}
    assert b'name="prompt"\r\n\r\nHashMap, ConcurrentHashMap' in seen["body"]
