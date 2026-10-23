from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings

HEADERS = {"X-Assistant-Request": "1"}


def test_feedback_request_in_demo_is_explicit_and_never_fabricates_a_review(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Study", "request_id": "w"}, headers=HEADERS
        ).json()
        attempt = client.post(
            f"/api/v1/workspaces/{workspace['id']}/attempts",
            json={"prompt": "Explain atomicity", "answer": "All or nothing", "request_id": "a"},
            headers=HEADERS,
        ).json()
        response = client.post(
            f"/api/v1/attempts/{attempt['id']}/feedback",
            json={"request_id": "review"},
            headers=HEADERS,
        )
        assert response.status_code == 200
        assert response.json()["job"] is None
        assert response.json()["mode"] == "demo"
        assert "no model" in response.json()["message"].lower()
        assert client.get(f"/api/v1/attempts/{attempt['id']}").json()["feedback"] == []
        missing = client.post(
            "/api/v1/attempts/other-owner-attempt/feedback",
            json={"request_id": "missing"},
            headers=HEADERS,
        )
        assert missing.status_code == 404


def test_an_attempt_cannot_attach_itself_to_a_missing_or_foreign_action(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Study", "request_id": "w"}, headers=HEADERS
        ).json()
        response = client.post(
            f"/api/v1/workspaces/{workspace['id']}/attempts",
            json={
                "prompt": "Explain",
                "answer": "A response",
                "action_id": "missing",
                "request_id": "bad",
            },
            headers=HEADERS,
        )
        assert response.status_code == 404
