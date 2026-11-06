"""Voice mode, phase 1: read aloud and write down through the local speech server, with the
browser as the fallback when there is none."""

import json

import httpx2
import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.voice.speech import SpeechConfig, SpeechServer, speakable

HEADERS = {"X-Assistant-Request": "1"}
CONFIG = SpeechConfig("http://speech/v1", "kokoro", "whisper", "af_heart")


def server(handler) -> SpeechServer:
    client = httpx2.AsyncClient(
        base_url="http://speech/v1/", transport=httpx2.MockTransport(handler)
    )
    return SpeechServer(CONFIG, client=client)


@pytest.fixture
def app(tmp_path, clock):
    return create_app(
        Settings(_env_file=None, data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock
    )


def test_replies_are_read_without_code_markup_or_links():
    text = (
        "## Mutex\n\nA **mutex** is a [lock](https://x.y) [1].\n\n"
        "```java\nlock.lock();\n```\n- one\n- `two`"
    )
    assert speakable(text) == "Mutex\n\nA mutex is a lock .\none\ntwo"


@pytest.mark.asyncio
async def test_voice_discovery_names_the_configured_model_for_mlx_audio():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.params.get("model") != CONFIG.tts_model:
            return httpx2.Response(400, json={"detail": "model query parameter is required"})
        return httpx2.Response(200, json={"data": [{"id": "bf_emma"}]})

    speech = server(handler)
    try:
        status = await speech.status()
        assert [voice["id"] for voice in status["voices"]] == ["bf_emma"]
        assert len(seen) == 1
        assert seen[0].url.path == "/v1/audio/voices"
    finally:
        await speech._client.aclose()


@pytest.mark.asyncio
async def test_voice_discovery_keeps_defaults_for_servers_without_a_voice_list():
    speech = server(lambda request: httpx2.Response(404))
    try:
        status = await speech.status()
        assert status["reachable"] is True
        assert status["fallback"] is None
        assert "af_heart" in [voice["id"] for voice in status["voices"]]
    finally:
        await speech._client.aclose()


def test_with_no_speech_server_the_app_points_to_the_browser(app):
    with TestClient(app) as client:
        status = client.get("/api/v1/voice").json()
        assert status["server"] == {
            "configured": False, "reachable": False, "voices": [], "fallback": "browser",
        }  # fmt: skip
        refused = client.post("/api/v1/voice/speak", json={"text": "Hi"}, headers=HEADERS)
        assert refused.status_code == 409 and refused.json()["details"]["fallback"] == "browser"


def test_speak_sends_the_cleaned_text_with_the_owners_voice_and_streams_audio(app):
    seen = {}

    def handler(request):
        if request.url.path.endswith("/audio/voices"):
            return httpx2.Response(200, json={"voices": ["af_heart", "hf_alpha"]})
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, content=b"ID3audio", headers={"content-type": "audio/mpeg"})

    app.state.services.speech = server(handler)
    with TestClient(app) as client:
        client.put(
            "/api/v1/settings/voice", json={"voice": "hf_alpha", "speed": 1.2}, headers=HEADERS
        )
        voices = client.get("/api/v1/voice").json()["server"]["voices"]
        assert [v["id"] for v in voices] == ["af_heart", "hf_alpha"]
        assert voices[1]["label"] == "Alpha (Hindi, female)"
        audio = client.post("/api/v1/voice/speak", json={"text": "**Namaste**"}, headers=HEADERS)
    assert audio.status_code == 200 and audio.content == b"ID3audio"
    assert audio.headers["content-type"] == "audio/mpeg"
    assert seen["body"] == {
        "model": "kokoro", "input": "Namaste", "voice": "hf_alpha",
        "response_format": "mp3", "speed": 1.2,
    }  # fmt: skip


def test_transcribe_returns_the_text_and_passes_the_language(app):
    seen = {}

    def handler(request):
        seen["body"] = request.content
        return httpx2.Response(200, json={"text": " What is a mutex? "})

    app.state.services.speech = server(handler)
    with TestClient(app) as client:
        client.put("/api/v1/settings/voice", json={"language": "en"}, headers=HEADERS)
        result = client.post(
            "/api/v1/voice/transcribe",
            files={"audio": ("clip.webm", b"\x1a\x45audio", "audio/webm")},
            headers=HEADERS,
        )
    assert result.json() == {"text": "What is a mutex?"}
    assert b'name="model"\r\n\r\nwhisper' in seen["body"]
    assert b'name="language"\r\n\r\nen' in seen["body"]


def test_a_stopped_speech_server_is_reported_not_crashed(app):
    def down(request):
        raise httpx2.ConnectError("refused", request=request)

    app.state.services.speech = server(down)
    with TestClient(app) as client:
        status = client.get("/api/v1/voice").json()["server"]
        assert status["reachable"] is False and status["fallback"] == "browser"
        failed = client.post("/api/v1/voice/speak", json={"text": "Hi"}, headers=HEADERS)
    assert failed.status_code == 503 and failed.json()["code"] == "voice_unavailable"


def test_voice_settings_keep_what_was_not_changed(app):
    with TestClient(app) as client:
        first = client.put(
            "/api/v1/settings/voice", json={"enabled": True, "auto_read": True}, headers=HEADERS
        ).json()
        second = client.put("/api/v1/settings/voice", json={"speed": 0.9}, headers=HEADERS).json()
        bad = client.put("/api/v1/settings/voice", json={"speed": 5}, headers=HEADERS)
    assert first["enabled"] and second["auto_read"] and second["speed"] == 0.9
    assert bad.status_code == 422


@pytest.mark.parametrize("fence", ["~~~", "````"])
def test_speech_skips_variable_fences_including_unclosed_final_blocks(fence):
    assert (
        speakable(f"Before.\n{fence}python\nprint('secret')\n{fence}\nAfter.") == "Before.\nAfter."
    )
    assert speakable(f"Before.\n{fence}python\nprint('secret')") == "Before."


@pytest.mark.parametrize("fence", ["```", "~~~", "````"])
@pytest.mark.parametrize(
    "prefix,heading",
    [
        ("> ", ""),
        ("    ", "1. Example:\n\n"),
        ("> > ", ""),
        ("     ", "1. Example:\n   - Inner:\n\n"),
    ],
)
def test_speech_skips_fences_nested_in_quotes_and_lists(prefix, heading, fence):
    text = (
        f"Before.\n{heading}{prefix}{fence}python\n"
        f"{prefix}# A comment.\n{prefix}print('secret')\n{prefix}{fence}\nAfter."
    )
    spoken = speakable(text)
    assert "Before." in spoken and "After." in spoken
    assert "secret" not in spoken and "comment" not in spoken and "python" not in spoken


@pytest.mark.parametrize("prefix,heading", [("> ", ""), ("    ", "1. Example:\n\n")])
def test_speech_keeps_prose_after_an_unfinished_container_fence(prefix, heading):
    text = f"Before.\n{heading}{prefix}```python\n{prefix}print('silent')\n\nAfter."
    spoken = speakable(text)
    assert "After." in spoken and "silent" not in spoken


def test_speech_skips_lazy_list_continuation_in_unfinished_code():
    text = "1. Example:\n\n    ```python\n    # A comment.\nprint('secret');\n"
    assert "secret" not in speakable(text)


@pytest.mark.parametrize("fence", ["```", "~~~", "````"])
@pytest.mark.parametrize("opener,prefix", [("- > ", "  > "), ("> - > ", ">   > ")])
def test_speech_skips_mixed_list_quote_fences(fence, opener, prefix):
    text = (
        f"Before.\n{opener}{fence}python\n{prefix}# A comment.\n"
        f"{prefix}print('secret')\n{prefix}{fence}\nAfter."
    )
    spoken = speakable(text)
    assert "After." in spoken and "secret" not in spoken


@pytest.mark.asyncio
async def test_audio_cache_identity_changes_with_synthesis_configuration():
    first = server(lambda request: httpx2.Response(404))
    changed = SpeechServer(
        SpeechConfig(CONFIG.url, "different-model", CONFIG.stt_model, CONFIG.voice),
        client=httpx2.AsyncClient(
            transport=httpx2.MockTransport(lambda request: httpx2.Response(404)),
            base_url=CONFIG.url,
        ),
    )
    try:
        original = (await first.status())["cache_key"]
        assert len(original) == 64
        assert original == (await first.status())["cache_key"]
        assert original != (await changed.status())["cache_key"]
    finally:
        await first._client.aclose()
        await changed._client.aclose()
