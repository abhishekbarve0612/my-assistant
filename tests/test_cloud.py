"""On a cloud host (Render) the parts that live on the owner's Mac switch off instead of
stopping the app from starting."""

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.companion.push import push_contact
from assistant.config import Settings

PASSPHRASE = "correct horse battery staple"


def cloud_settings(tmp_path, monkeypatch, **extra) -> Settings:
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "me.onrender.com")
    # The test suite turns embeddings off; the Mac's default is an Ollama model.
    monkeypatch.setenv("ASSISTANT_EMBEDDINGS_MODEL", "nomic-embed-text")
    return Settings(data_dir=tmp_path, bind_host="0.0.0.0", **extra)


def test_render_is_detected_and_its_host_is_allowed(tmp_path, monkeypatch):
    settings = cloud_settings(tmp_path, monkeypatch)
    assert settings.cloud
    assert "me.onrender.com" in settings.allowed_hosts
    assert settings.public_host == "me.onrender.com"
    assert push_contact(settings) == "https://me.onrender.com"


def test_mac_bind_and_port_are_replaced_by_renders(tmp_path, monkeypatch):
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("ASSISTANT_PORT", "8000")
    monkeypatch.setenv("ASSISTANT_BIND_HOST", "127.0.0.1")
    monkeypatch.setenv("RENDER", "true")
    settings = Settings(data_dir=tmp_path)
    assert (settings.bind_host, settings.port) == ("0.0.0.0", 10000)


def test_mac_only_parts_switch_off(tmp_path, monkeypatch):
    settings = cloud_settings(
        tmp_path,
        monkeypatch,
        phone_host="my-mac.tail1234.ts.net",
        speech="local",
        searxng_url="http://127.0.0.1:8888",
        reranker_url="http://127.0.0.1:8012",
        backup_dir="~/Library/Mobile Documents/com~apple~CloudDocs/assistant",
    )
    assert settings.phone_host is None
    assert "my-mac.tail1234.ts.net" not in settings.allowed_hosts
    assert settings.speech == "off"
    assert settings.embeddings_model == "off"
    assert settings.searxng_url is None
    assert settings.reranker_url is None
    assert settings.backup_dir is None
    assert len(settings.cloud_switched_off) == 6
    assert settings.google_redirect_uri == "https://me.onrender.com/api/v1/calendar/callback"
    assert settings.google_mail_redirect_uri == "https://me.onrender.com/api/v1/mail/callback"


def test_remote_services_are_kept(tmp_path, monkeypatch):
    settings = cloud_settings(
        tmp_path,
        monkeypatch,
        ollama_url="https://ollama.example.com",
        searxng_url="https://search.example.com",
    )
    assert settings.embeddings_model == "nomic-embed-text"
    assert settings.searxng_url == "https://search.example.com"


def test_mac_keeps_its_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    settings = Settings(data_dir=tmp_path, phone_host="my-mac.tail1234.ts.net", speech="local")
    assert not settings.cloud
    assert settings.phone_host == "my-mac.tail1234.ts.net"
    assert settings.speech == "local"
    assert settings.google_redirect_uri.startswith("http://127.0.0.1")


def test_cloud_start_with_a_tailscale_host_and_passphrase(tmp_path, monkeypatch):
    settings = cloud_settings(
        tmp_path, monkeypatch, phone_host="my-mac.tail1234.ts.net", owner_passphrase=PASSPHRASE
    )
    app = create_app(settings)
    with TestClient(app, base_url="https://me.onrender.com") as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/auth/session").json()["mode"] != "loopback"


def test_cloud_start_without_passphrase_says_where_to_set_it(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="Render dashboard"):
        create_app(cloud_settings(tmp_path, monkeypatch))
