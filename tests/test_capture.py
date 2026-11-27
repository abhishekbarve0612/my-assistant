"""Capture from the browser (V4 task K): a capture lands as a source with its URL and title,
what was previewed is what is saved, a revoked token is refused, and cookies are never used."""

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.identity.routes import SESSION_COOKIE
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.vault import EncryptedStudyVault

HEADERS = {"X-Assistant-Request": "1"}
TEXT = "Raft elects a leader with randomised timeouts.\n\nA leader needs a majority of votes."


@pytest.fixture
def setup(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    services = app.state.services
    ctx = services.identity.local_context()
    workspace = services.workspaces.create(ctx, "Distributed systems", "w1")["id"]
    with TestClient(app) as client:
        yield app, client, workspace


def device(client) -> dict:
    response = client.post("/api/v1/capture/devices", json={"name": "Mac"}, headers=HEADERS)
    assert response.status_code == 201
    return response.json()


def bearer(token: str) -> dict:
    return {**HEADERS, "Authorization": f"Bearer {token}"}


class MemoryKeys:
    def __init__(self):
        self.values = {}

    def get(self, owner_id):
        return self.values.get(owner_id)

    def set(self, owner_id, key):
        self.values[owner_id] = key

    def delete(self, owner_id):
        self.values.pop(owner_id, None)


def capture(client, token: str, workspace: str, **extra):
    body = {
        "workspace_id": workspace,
        "url": "https://course.example/raft/lesson-3",
        "title": "Lesson 3: Leader election",
        "text": TEXT,
        "selection": False,
        "request_id": "cap-1",
        **extra,
    }
    return client.post("/api/v1/capture", json=body, headers=bearer(token))


def test_a_capture_lands_as_a_source_with_its_url_title_and_exact_text(setup):
    app, client, workspace = setup
    token = device(client)["token"]
    assert client.get("/api/v1/capture/workspaces", headers=bearer(token)).json() == [
        {"id": workspace, "title": "Distributed systems"}
    ]
    saved = capture(client, token, workspace).json()
    assert saved["name"] == "Lesson 3: Leader election" and saved["characters"] == len(TEXT)

    (source,) = client.get(f"/api/v1/workspaces/{workspace}/sources", headers=HEADERS).json()[
        "items"
    ]
    assert source["name"] == "Lesson 3: Leader election"
    assert source["origin"]["type"] == "capture"
    assert source["origin"]["url"] == "https://course.example/raft/lesson-3"
    with app.state.db.read() as conn:
        stored = "\n\n".join(
            r["text"]
            for r in conn.execute(
                "SELECT text FROM source_chunks WHERE source_id = ? ORDER BY ordinal",
                (saved["source_id"],),
            )
        )
    assert " ".join(stored.split()) == " ".join(TEXT.split())  # what was previewed
    # A retry with the same request ID does not save twice.
    assert capture(client, token, workspace).json()["source_id"] == saved["source_id"]


def test_a_revoked_or_missing_token_is_refused(setup):
    _, client, workspace = setup
    made = device(client)
    assert client.get("/api/v1/capture/devices", headers=HEADERS).json()[0]["name"] == "Mac"
    client.delete(f"/api/v1/capture/devices/{made['id']}", headers=HEADERS)
    refused = capture(client, made["token"], workspace)
    assert refused.status_code == 401 and refused.json()["code"] == "unauthenticated"
    assert client.get("/api/v1/capture/workspaces", headers=HEADERS).status_code == 401
    assert client.get("/api/v1/capture/devices", headers=HEADERS).json() == []


def test_a_session_cookie_alone_never_captures(setup):
    app, client, workspace = setup
    identity = app.state.services.identity
    identity.initialize("a long enough passphrase")
    client.cookies.set(SESSION_COOKIE, identity.login("a long enough passphrase"))
    response = client.post(
        "/api/v1/capture",
        json={
            "workspace_id": workspace,
            "url": "https://a.example",
            "text": "x",
            "request_id": "r",
        },
        headers=HEADERS,
    )
    assert response.status_code == 401


def test_only_web_pages_and_only_his_workspaces(setup):
    _, client, workspace = setup
    token = device(client)["token"]
    refused = capture(client, token, workspace, url="file:///etc/passwd", request_id="c2")
    assert refused.json()["code"] == "invalid"
    missing = capture(client, token, "not-a-workspace", request_id="c3")
    assert missing.status_code == 404


def test_the_browser_extension_can_save_from_its_own_origin_with_a_token_only(setup):
    _, client, workspace = setup
    token = device(client)["token"]
    extension = {"Origin": "chrome-extension://abcdefghijklmnop"}
    saved = client.post(
        "/api/v1/capture",
        json={"workspace_id": workspace, "url": "https://a.example/p", "title": "P",
              "text": TEXT, "request_id": "ext-1"},
        headers={**bearer(token), **extension},
    )  # fmt: skip
    assert saved.status_code == 201, saved.text
    # Without a token, or on any other route, a foreign origin is still refused.
    no_token = client.post(
        "/api/v1/capture",
        json={"workspace_id": workspace, "url": "https://a.example", "text": "x",
              "request_id": "ext-2"},
        headers={**HEADERS, **extension},
    )  # fmt: skip
    assert no_token.status_code == 403
    other = client.post(
        "/api/v1/workspaces",
        json={"title": "Nope", "request_id": "ext-3"},
        headers={**bearer(token), **extension},
    )
    assert other.status_code == 403


def test_save_and_make_notes_queues_a_note_from_the_capture(setup):
    app, client, workspace = setup
    token = device(client)["token"]
    saved = capture(client, token, workspace, make_notes=True).json()
    ctx = app.state.services.identity.local_context()
    job = app.state.services.jobs.get(ctx, saved["notes_job_id"])
    assert job.kind == "make_notes" and job.payload["source_ids"] == [saved["source_id"]]
    assert "notes_job_id" not in capture(client, token, workspace, request_id="cap-2").json()


def test_study_capture_is_private_and_never_ingested_as_a_library_source(setup, clock):
    app, client, _ = setup
    services = app.state.services
    ctx = services.identity.local_context()
    keys = MemoryKeys()
    services.study_coach = StudyCoachService(
        app.state.db,
        clock,
        EncryptedStudyVault(app.state.db, keys, clock.now),
    )
    setup_result = services.study_coach.setup(ctx)
    services.study_coach.confirm_recovery(ctx, setup_result["recovery_key"])
    track = services.study_coach.create_track(
        ctx,
        {
            "title": "30-day systems prep",
            "goal": "Prepare for a systems design interview",
            "target_date": "2026-11-21",
            "weekly_minutes": 300,
            "subscription_ids": [],
        },
        "track-1",
    )
    token = device(client)["token"]
    assert client.get("/api/v1/capture/study-tracks", headers=bearer(token)).json() == [
        {"id": track["id"], "title": track["title"]}
    ]
    private_text = "A confidential paid-course outline"
    saved = client.post(
        "/api/v1/capture/study",
        headers=bearer(token),
        json={
            "track_id": track["id"],
            "url": "https://course.example/plan?token=private#module",
            "title": "Course plan",
            "text": private_text,
            "selection": True,
            "request_id": "study-capture-1",
        },
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["url"] == "https://course.example/plan"
    assert services.study_coach.source(ctx, track["id"], saved.json()["id"])["text"] == private_text
    assert "text" not in services.study_coach.data(ctx)["sources"][0]
    with app.state.db.read() as conn:
        ciphertext = conn.execute(
            "SELECT ciphertext FROM study_vaults WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone()["ciphertext"]
        assert conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM source_chunks").fetchone()[0] == 0
    assert private_text not in ciphertext
