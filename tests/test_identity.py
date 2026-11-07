from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.core.contracts import DomainError

HEADERS = {"X-Assistant-Request": "1"}


def remote_settings(tmp_path, **extra) -> Settings:
    return Settings(
        data_dir=tmp_path, bind_host="100.64.0.5", allowed_hosts=["testserver"], **extra
    )


def initialise(tmp_path, clock, passphrase="correct horse battery staple"):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    app.state.services.identity.initialize(passphrase)
    return passphrase


def test_loopback_needs_no_passphrase(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        response = client.get("/api/v1/auth/session")
    assert response.status_code == 200
    assert response.json()["mode"] == "loopback"


def test_remote_bind_without_owner_refuses_to_start(tmp_path):
    with pytest.raises(RuntimeError, match="initialise"):
        create_app(remote_settings(tmp_path))


def test_remote_bind_auto_initialises_with_owner_passphrase(tmp_path):
    settings = remote_settings(tmp_path, owner_passphrase="correct horse battery staple")
    app = create_app(settings)
    assert app.state.services.identity.is_initialised()


def test_remote_bind_requires_login_and_logout_revokes(tmp_path, clock):
    passphrase = initialise(tmp_path, clock)
    app = create_app(remote_settings(tmp_path), clock=clock)
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/api/v1/workspaces").status_code == 401
        bad = client.post("/api/v1/auth/login", json={"passphrase": "nope"}, headers=HEADERS)
        assert bad.status_code == 401
        ok = client.post("/api/v1/auth/login", json={"passphrase": passphrase}, headers=HEADERS)
        assert ok.status_code == 200
        cookie = ok.headers["set-cookie"].lower()
        assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
        assert client.get("/api/v1/workspaces").status_code == 200
        assert client.post("/api/v1/auth/logout", headers=HEADERS).status_code == 200
        assert client.get("/api/v1/workspaces").status_code == 401


def test_sessions_expire_when_idle_and_at_absolute_limit(tmp_path, clock):
    passphrase = initialise(tmp_path, clock)
    app = create_app(remote_settings(tmp_path), clock=clock)
    identity = app.state.services.identity
    token = identity.login(passphrase)
    clock.advance(days=6)
    identity.authenticate(token)
    clock.advance(days=8)
    with pytest.raises(DomainError) as err:
        identity.authenticate(token)
    assert err.value.code == "unauthenticated"

    token = identity.login(passphrase)
    for _ in range(5):
        clock.advance(days=6)
        identity.authenticate(token)
    clock.advance(days=1)
    with pytest.raises(DomainError):
        identity.authenticate(token)


def test_failed_logins_are_rate_limited(tmp_path, clock):
    passphrase = initialise(tmp_path, clock)
    identity = create_app(remote_settings(tmp_path), clock=clock).state.services.identity
    for _ in range(5):
        with pytest.raises(DomainError):
            identity.login("wrong")
    with pytest.raises(DomainError) as err:
        identity.login(passphrase)
    assert err.value.code == "too_many_attempts"
    clock.advance(minutes=16)
    assert identity.login(passphrase)


def test_passphrase_is_stored_as_argon2id(tmp_path, clock):
    initialise(tmp_path, clock, "a long enough passphrase")
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    with app.state.db.read() as conn:
        stored = conn.execute("SELECT passphrase_hash FROM owner_credentials").fetchone()[0]
    assert stored.startswith("$argon2id$")
    assert "a long enough passphrase" not in stored


def test_short_passphrase_is_rejected(tmp_path, clock):
    with pytest.raises(DomainError) as err:
        initialise(tmp_path, clock, "short")
    assert err.value.code == "invalid"


def test_cross_origin_and_headerless_mutations_fail(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    body = {"title": "Java", "request_id": "r1"}
    with TestClient(app) as client:
        assert client.post("/api/v1/workspaces", json=body).status_code == 403
        evil = {**HEADERS, "Origin": "https://evil.example"}
        assert client.post("/api/v1/workspaces", json=body, headers=evil).status_code == 403
        same = {**HEADERS, "Origin": "http://testserver"}
        assert client.post("/api/v1/workspaces", json=body, headers=same).status_code == 201


def test_unknown_host_is_rejected(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["127.0.0.1"]))
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 400


@pytest.fixture
def clock():
    from datetime import UTC, datetime

    return FrozenClock(datetime(2026, 10, 22, 4, 30, tzinfo=UTC))


def test_frozen_clock_advances():
    from datetime import UTC, datetime

    c = FrozenClock(datetime(2026, 1, 1, tzinfo=UTC))
    c.advance(days=1)
    assert c.now() - datetime(2026, 1, 1, tzinfo=UTC) == timedelta(days=1)


def test_init_command_sets_passphrase_without_echo(tmp_path, monkeypatch):
    from assistant import __main__ as cli

    prompts = []

    def fake_getpass(prompt):
        prompts.append(prompt)
        return "correct horse battery staple"

    monkeypatch.setenv("ASSISTANT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli.getpass, "getpass", fake_getpass)
    cli.main(["init"])
    assert len(prompts) == 2
    create_app(remote_settings(tmp_path))  # a remote bind now starts
