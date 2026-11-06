"""The dedicated Notes contracts through the authenticated application boundary."""

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.app import create_app
from assistant.config import Settings
from assistant.sources.models import SourceInput
from v3_support import HEADERS, run_jobs


@pytest.fixture
def api(tmp_path, clock):
    agent_jobs.configure({})
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock)
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Notes", "workspace")["id"]
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput("text", "Queues", b"A queue removes items in the order they arrived."),
        "source-import",
    )
    yield TestClient(app), s, ctx, workspace, source
    agent_jobs.configure({})


def test_prepare_clarify_generate_and_open_saved_article(api):
    client, s, ctx, workspace, source = api
    base = f"/api/v1/workspaces/{workspace}/notes"
    response = client.post(
        f"{base}/prepare",
        json={
            "source_ids": [source.source_id],
            "prompt": "Explain FIFO",
            "request_id": "prepare",
        },
        headers=HEADERS,
    )
    assert response.status_code == 202, response.text
    plan_id = response.json()["job"]["id"]
    run_jobs(s)
    plan = client.get(f"/api/v1/jobs/{plan_id}").json()
    assert plan["state"] == "succeeded" and plan["result"]["brief"]["questions"] == []
    command = {"preparation_id": plan_id, "approach_id": "explain", "request_id": "generate"}
    first = client.post(f"{base}/generate", json=command, headers=HEADERS)
    again = client.post(f"{base}/generate", json=command, headers=HEADERS)
    assert first.status_code == 202 and first.json() == again.json()
    run_jobs(s)
    job = s.jobs.get(ctx, first.json()["job"]["id"])
    assert job.state == "succeeded", job.error
    opened = client.get(f"/api/v1/notes/{job.result['note_id']}")
    assert opened.status_code == 200 and "queue removes items" in opened.json()["content"]


def test_reading_receipts_and_progress_starts_no_work_and_is_workspace_scoped(api):
    client, s, ctx, workspace, source = api
    other = s.workspaces.create(ctx, "Other", "other")["id"]
    with s.jobs.db.read() as conn:
        before = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    path = f"/api/v1/workspaces/{workspace}/sources/import-receipts/source-import"
    assert client.get(path).json()["result"]["source_id"] == source.source_id
    assert client.get(path.replace(workspace, other)).json()["result"] is None
    assert client.get(path.replace(workspace, "missing")).status_code == 404
    with s.jobs.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == before


def test_prepare_and_generate_reject_unknown_fields_and_workspace_replays(api):
    client, s, ctx, workspace, source = api
    path = f"/api/v1/workspaces/{workspace}/notes/prepare"
    command = {"source_ids": [source.source_id], "request_id": "prepare"}
    assert (
        client.post(path, json={**command, "unexpected": True}, headers=HEADERS).status_code == 422
    )
    first = client.post(path, json=command, headers=HEADERS)
    run_jobs(s)
    other = s.workspaces.create(ctx, "Other", "other")["id"]
    assert (
        client.post(path.replace(workspace, other), json=command, headers=HEADERS).status_code
        == 409
    )
    generate = f"/api/v1/workspaces/{workspace}/notes/generate"
    article = {
        "preparation_id": first.json()["job"]["id"],
        "approach_id": "explain",
        "request_id": "article",
    }
    assert (
        client.post(generate, json={**article, "unexpected": True}, headers=HEADERS).status_code
        == 422
    )
    assert client.post(generate, json=article, headers=HEADERS).status_code == 202
    assert (
        client.post(generate.replace(workspace, other), json=article, headers=HEADERS).status_code
        == 409
    )
