from pathlib import Path

import requests
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.calendar.google import GoogleOAuth
from assistant.config import Settings
from assistant.study_coach.email import StudyEmailService
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.vault import EncryptedStudyVault

HEADERS = {"X-Assistant-Request": "1"}


class MemoryKeys:
    def __init__(self):
        self.values = {}

    def get(self, owner_id):
        return self.values.get(owner_id)

    def set(self, owner_id, key):
        self.values[owner_id] = key

    def delete(self, owner_id):
        self.values.pop(owner_id, None)


def test_study_coach_routes_mutate_only_the_encrypted_vault(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    services = app.state.services
    ctx = services.identity.local_context()
    services.study_coach = StudyCoachService(
        app.state.db,
        clock,
        EncryptedStudyVault(app.state.db, MemoryKeys(), clock.now),
    )
    with TestClient(app) as client:
        setup = client.post(
            "/api/v1/study-coach/vault",
            json={"request_id": "vault-setup-1"},
            headers=HEADERS,
        )
        assert setup.status_code == 201
        recovery = setup.json()["recovery_key"]
        assert client.post(
            "/api/v1/study-coach/vault/confirm-recovery",
            json={"recovery_key": recovery},
            headers=HEADERS,
        ).status_code == 200

        subscription = client.post(
            "/api/v1/study-coach/subscriptions",
            json={
                "name": "Interview course",
                "provider": "Example Academy",
                "subject": "System design",
                "request_id": "subscription-1",
            },
            headers=HEADERS,
        )
        assert subscription.status_code == 201, subscription.text
        track = client.post(
            "/api/v1/study-coach/tracks",
            json={
                "title": "30-day systems prep",
                "goal": "Prepare for a systems design interview",
                "target_date": "2026-11-21",
                "weekly_minutes": 300,
                "subscription_ids": [subscription.json()["id"]],
                "request_id": "track-1",
            },
            headers=HEADERS,
        )
        assert track.status_code == 201, track.text
        track_id = track.json()["id"]

        settings = client.patch(
            "/api/v1/study-coach/settings",
            json={
                "enabled": True,
                "availability": {"thu": 30},
                "channels": {"telegram": True},
                "request_id": "settings-1",
            },
            headers=HEADERS,
        )
        assert settings.status_code == 200, settings.text
        assert settings.json()["availability"]["thu"] == 30

        changed = client.patch(
            f"/api/v1/study-coach/tracks/{track_id}",
            json={"status": "paused", "request_id": "track-pause-1"},
            headers=HEADERS,
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["status"] == "paused"

        deletion = client.request(
            "DELETE",
            f"/api/v1/study-coach/tracks/{track_id}",
            json={"request_id": "track-delete-1"},
            headers=HEADERS,
        )
        assert deletion.status_code == 200, deletion.text
        data = client.get("/api/v1/study-coach/data")
        assert data.status_code == 200
        assert data.json()["tracks"] == []
        assert data.json()["settings"]["enabled"] is True
        assert data.json()["subscriptions"][0]["id"] == subscription.json()["id"]

        deleted_subscription = client.request(
            "DELETE",
            f"/api/v1/study-coach/subscriptions/{subscription.json()['id']}",
            json={"request_id": "subscription-delete-1"},
            headers=HEADERS,
        )
        assert deleted_subscription.status_code == 200, deleted_subscription.text
        assert client.get("/api/v1/study-coach/data").json()["subscriptions"] == []

    with app.state.db.read() as conn:
        encrypted = conn.execute(
            "SELECT ciphertext FROM study_vaults WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone()["ciphertext"]
    assert "Interview course" not in encrypted


def test_deleting_vault_disconnects_and_revokes_study_gmail_token(
    tmp_path, clock, monkeypatch
):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    services = app.state.services
    ctx = services.identity.local_context()
    keys = MemoryKeys()
    coach = StudyCoachService(
        app.state.db,
        clock,
        EncryptedStudyVault(app.state.db, keys, clock.now),
    )
    services.study_coach = coach
    setup = coach.setup(ctx)
    coach.confirm_recovery(ctx, setup["recovery_key"])
    coach.set_verified_email(ctx, "owner@example.com")
    with app.state.db.write() as conn:
        conn.execute(
            "INSERT INTO study_mail_links (owner_id, state, connected_at, updated_at)"
            " VALUES (?, 'connected', ?, ?)",
            (ctx.owner_id, clock.now().isoformat(), clock.now().isoformat()),
        )

    token_path = tmp_path / "secrets" / "google-study-mail-token.json"
    token_path.parent.mkdir(parents=True)
    token_path.write_text('{"refresh_token":"fake-refresh-token"}')
    oauth = GoogleOAuth(
        Path("unused-client-secrets.json"),
        "http://127.0.0.1:8000/api/v1/study-coach/email/callback",
        token_path,
    )
    revocations = []

    def revoke(url, *, params, timeout):
        revocations.append((url, params, timeout))
        return requests.Response()

    monkeypatch.setattr("assistant.calendar.google.requests.post", revoke)
    services.study_email = StudyEmailService(
        app.state.db, clock, coach, oauth=oauth, sender_factory=lambda: None
    )

    with TestClient(app) as client:
        response = client.request(
            "DELETE",
            "/api/v1/study-coach/vault",
            json={"request_id": "delete-vault-with-gmail"},
            headers=HEADERS,
        )

    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": True}
    assert not token_path.exists()
    assert revocations == [
        ("https://oauth2.googleapis.com/revoke", {"token": "fake-refresh-token"}, 10)
    ]
    assert keys.get(ctx.owner_id) is None
    with app.state.db.read() as conn:
        assert conn.execute(
            "SELECT 1 FROM study_vaults WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone() is None
        assert conn.execute(
            "SELECT 1 FROM study_mail_links WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone() is None
