"""Erased retry snapshots must not be mistaken for live resource responses."""

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError


def test_erased_job_receipt_is_controlled_not_found(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path), clock=clock)
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Disposable", "workspace")["id"]
    s.jobs.enqueue(ctx, workspace, "synthetic.noop", {"note": "temporary"}, "queued")
    s.deletions.apply(ctx, "workspace", workspace, "delete")
    with pytest.raises(DomainError) as raised:
        s.jobs.enqueue(ctx, workspace, "synthetic.noop", {"note": "temporary"}, "queued")
    assert raised.value.code == "not_found"


def test_erased_creation_receipt_never_returns_a_false_success_shape(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    client = TestClient(app)
    headers = {"X-Assistant-Request": "1"}
    body = {"title": "Disposable", "request_id": "workspace"}
    made = client.post("/api/v1/workspaces", json=body, headers=headers).json()
    s = app.state.services
    s.deletions.apply(s.identity.local_context(), "workspace", made["id"], "delete")
    replay = client.post("/api/v1/workspaces", json=body, headers=headers)
    assert replay.status_code == 404 and replay.json()["code"] == "not_found"
