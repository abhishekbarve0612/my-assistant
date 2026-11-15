import uuid

from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from test_notebook_documents import document

HEADERS = {"X-Assistant-Request": "1"}


def test_notebook_route_roundtrip(tmp_path, clock):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, provider_mode="demo"), clock)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        wid = client.post(
            "/api/v1/workspaces",
            json={"title": "Study", "request_id": "workspace"},
            headers=HEADERS,
        ).json()["id"]
        pid = uuid.uuid4().hex
        base = f"/api/v1/workspaces/{wid}/notebooks/pages/{pid}"
        draft = client.put(
            base + "/draft",
            json=dict(
                document=document(), base_draft_revision=0, device_id="test", request_id="ck"
            ),
            headers=HEADERS,
        )
        assert draft.status_code == 200, draft.text
        saved = client.post(
            base + "/commit",
            json=dict(checkpoint_id=draft.json()["checkpoint_id"], request_id="save"),
            headers=HEADERS,
        )
        assert saved.status_code == 200, saved.text
        assert client.get(f"/api/v1/notebooks/pages/{pid}").json()["document"]["title"] == "Study"
        assert client.get(f"/api/v1/workspaces/{wid}/notebooks").status_code == 200


def test_legacy_conversion_is_a_recoverable_copy(tmp_path, clock):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, provider_mode="demo"), clock)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        wid = client.post(
            "/api/v1/workspaces",
            json={"title": "Study", "request_id": "workspace"},
            headers=HEADERS,
        ).json()["id"]
        tree = client.get(f"/api/v1/workspaces/{wid}/library").json()
        original = client.post(
            f"/api/v1/workspaces/{wid}/library/operations",
            json={
                "operation": {
                    "type": "create_note",
                    "kind": "my_note",
                    "title": "Original",
                    "markdown": "# Concept\nOriginal text",
                },
                "expected_revision": tree["revision"],
                "request_id": "legacy",
            },
            headers=HEADERS,
        ).json()
        note = client.get(f"/api/v1/notes/{original['id']}").json()
        pid = uuid.uuid4().hex
        body = {
            "note_id": note["id"],
            "revision": note["revision"],
            "page_id": pid,
            "request_id": "convert",
        }
        first = client.post(
            f"/api/v1/workspaces/{wid}/notebooks/convert", json=body, headers=HEADERS
        )
        assert first.status_code == 200, first.text
        assert (
            client.post(
                f"/api/v1/workspaces/{wid}/notebooks/convert", json=body, headers=HEADERS
            ).json()
            == first.json()
        )
        assert (
            client.get(f"/api/v1/notes/{original['id']}").json()["content"]
            == "# Concept\nOriginal text"
        )
