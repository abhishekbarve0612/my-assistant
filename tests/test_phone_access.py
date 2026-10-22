"""Phone access through `tailscale serve`: the app stays on loopback, but every request that
arrives through the proxy, or for the phone's host name, needs a signed-in session."""

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings

HEADERS = {"X-Assistant-Request": "1"}
PHONE = "my-mac.tail1234.ts.net"
PASSPHRASE = "correct horse battery staple"


def settings(tmp_path, **extra) -> Settings:
    return Settings(data_dir=tmp_path, allowed_hosts=["testserver"], **extra)


def initialised(tmp_path, clock) -> None:
    app = create_app(settings(tmp_path), clock=clock)
    app.state.services.identity.initialize(PASSPHRASE)


def test_phone_host_is_allowed_and_needs_a_passphrase_to_start(tmp_path):
    configured = settings(tmp_path, phone_host="My-Mac.Tail1234.ts.net")
    assert configured.phone_host == PHONE
    assert PHONE in configured.allowed_hosts
    with pytest.raises(RuntimeError, match="passphrase"):
        create_app(configured)


def test_requests_for_the_phone_host_need_sign_in(tmp_path, clock):
    initialised(tmp_path, clock)
    app = create_app(settings(tmp_path, phone_host=PHONE), clock=clock)
    with TestClient(app, base_url=f"https://{PHONE}") as phone:
        assert phone.get("/api/v1/auth/session").json() == {
            "mode": "login",
            "authenticated": False,
        }
        assert phone.get("/api/v1/workspaces").status_code == 401
        origin = {**HEADERS, "Origin": f"https://{PHONE}"}
        ok = phone.post("/api/v1/auth/login", json={"passphrase": PASSPHRASE}, headers=origin)
        assert ok.status_code == 200
        assert "secure" in ok.headers["set-cookie"].lower()
        assert phone.get("/api/v1/workspaces").status_code == 200
        made = phone.post(
            "/api/v1/workspaces", json={"title": "Phone", "request_id": "w1"}, headers=origin
        )
        assert made.status_code == 201


def test_forwarded_requests_need_sign_in_even_for_a_loopback_host(tmp_path, clock):
    initialised(tmp_path, clock)
    app = create_app(settings(tmp_path, phone_host=PHONE), clock=clock)
    with TestClient(app) as client:
        assert client.get("/api/v1/workspaces").status_code == 200  # the laptop, directly
        proxied = {"X-Forwarded-For": "100.101.102.103"}
        assert client.get("/api/v1/workspaces", headers=proxied).status_code == 401
        forwarded = {"Forwarded": "for=100.101.102.103;proto=https"}
        assert client.get("/api/v1/workspaces", headers=forwarded).status_code == 401
        assert client.get("/api/v1/auth/session", headers=proxied).json()["mode"] == "login"


def test_a_proxy_without_phone_host_still_needs_sign_in(tmp_path, clock):
    """Even unconfigured, a forwarded request never gets passphrase-free access."""
    initialised(tmp_path, clock)
    app = create_app(settings(tmp_path), clock=clock)
    with TestClient(app) as client:
        headers = {"X-Forwarded-For": "100.101.102.103"}
        assert client.get("/api/v1/workspaces", headers=headers).status_code == 401
        assert client.get("/api/v1/workspaces").status_code == 200
