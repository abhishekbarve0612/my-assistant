import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.workspaces.service import WorkspaceService

HEADERS = {"X-Assistant-Request": "1"}


def test_owner_cannot_read_another_owners_workspace(db, clock, owner, other_owner):
    service = WorkspaceService(db, clock)
    with pytest.raises(DomainError) as err:
        service.get(other_owner, "workspace-a")
    assert err.value.code == "not_found"
    assert [w["id"] for w in service.list(owner)] == ["workspace-a"]
    with pytest.raises(DomainError):
        service.create_thread(other_owner, "workspace-a", "x", "tutor", "r1")


def test_create_is_idempotent_by_request_id(db, clock, owner):
    service = WorkspaceService(db, clock)
    first = service.create(owner, "Java", "r1")
    again = service.create(owner, "Java", "r1")
    assert first == again
    assert len(service.list(owner)) == 2  # the fixture's workspace plus this one


def test_threads_belong_to_their_workspace(db, clock, owner):
    service = WorkspaceService(db, clock)
    thread = service.create_thread(owner, "workspace-a", "Concurrency", "tutor", "r1")
    assert [t["id"] for t in service.list_threads(owner, "workspace-a")] == [thread["id"]]
    with pytest.raises(DomainError):
        service.create_thread(owner, "workspace-a", "x", "pirate", "r2")


def test_settings_defaults_and_validation(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        settings = client.get("/api/v1/settings").json()
        assert settings["directness"] == "direct"
        assert settings["initiative"] == "within_goals"
        assert settings["detail"] == "brief"
        assert settings["language"] == "english"
        assert settings["timezone"] == "Asia/Kolkata"
        bad = client.patch(
            "/api/v1/settings", json={"directness": "rude", "request_id": "s1"}, headers=HEADERS
        )
        assert bad.status_code == 422
        bad_tz = client.patch(
            "/api/v1/settings", json={"timezone": "Mars/Base", "request_id": "s2"}, headers=HEADERS
        )
        assert bad_tz.status_code == 422
        ok = client.patch(
            "/api/v1/settings", json={"directness": "blunt", "request_id": "s3"}, headers=HEADERS
        )
        assert ok.status_code == 200
        assert client.get("/api/v1/settings").json()["directness"] == "blunt"


def test_workspace_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        )
        assert created.status_code == 201
        workspace_id = created.json()["id"]
        thread = client.post(
            f"/api/v1/workspaces/{workspace_id}/threads",
            json={"title": "Locks", "role": "tutor", "request_id": "t1"},
            headers=HEADERS,
        )
        assert thread.status_code == 201
        listed = client.get(f"/api/v1/workspaces/{workspace_id}/threads").json()
        assert [t["title"] for t in listed["items"]] == ["Locks"]
        assert client.get("/api/v1/workspaces/nope/threads").status_code == 404
        missing_id = client.post("/api/v1/workspaces", json={"title": "x"}, headers=HEADERS)
        assert missing_id.status_code == 422
