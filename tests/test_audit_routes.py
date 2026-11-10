from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings

HEADERS = {"X-Assistant-Request": "1"}


def test_audit_routes_are_wired_and_empty_run_is_durable(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    with TestClient(app) as client:
        before = client.get("/api/v1/audits")
        assert before.status_code == 200
        assert before.json()["items"] == []
        response = client.post("/api/v1/audits", headers=HEADERS, json={"request_id": "run"})
        assert response.status_code == 202
        run = response.json()
        assert run["state"] == "completed" and run["total_units"] == 0
        assert client.get("/api/v1/audits").json()["items"][0]["id"] == run["id"]
        assert (
            client.post("/api/v1/audits", headers=HEADERS, json={"request_id": "run"}).json()["id"]
            == run["id"]
        )
        assert (
            client.post(
                f"/api/v1/audits/{run['id']}/read", headers=HEADERS, json={"request_id": "read"}
            ).status_code
            == 200
        )
        assert client.get("/api/v1/audits").json()["items"][0]["read"]
        assert (
            client.post(
                "/api/v1/audits", headers=HEADERS, json={"request_id": "bad", "cap_microusd": 0}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/audits",
                headers=HEADERS,
                json={"request_id": "bad2", "owner_id": "someone"},
            ).status_code
            == 422
        )
        assert (
            client.get(
                f"/api/v1/audits/{run['id']}/findings", params={"workspace_id": "not-owned"}
            ).status_code
            == 404
        )
