"""Study material from a notebook page: a guide via the notes engine, recall questions,
and bounded checkpoint history."""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.notebooks.lifecycle import prune_checkpoints
from test_notebook_documents import document

HEADERS = {"X-Assistant-Request": "1"}
TEXT = (
    "Spring beans are created by the container. Constructor injection makes the "
    "dependencies explicit and lets fields be final."
)


def _app(tmp_path, clock):
    return create_app(Settings(_env_file=None, data_dir=tmp_path, provider_mode="demo"), clock)


def _workspace(client):
    return client.post(
        "/api/v1/workspaces", json={"title": "Study", "request_id": "workspace"}, headers=HEADERS
    ).json()["id"]


def _doc(text, title):
    doc = document(text)
    doc["title"] = title
    return doc


def _payload(app, job_id):
    import json

    with app.state.db.read() as conn:
        row = conn.execute("SELECT kind, payload_json FROM jobs WHERE id=?", (job_id,)).fetchone()
    return row["kind"], json.loads(row["payload_json"])


def _page(client, wid, text=TEXT, title="Study", n="1"):
    pid = uuid.uuid4().hex
    draft_revision, note_revision = 0, None
    base = f"/api/v1/workspaces/{wid}/notebooks/pages/{pid}"
    draft = client.put(
        base + "/draft",
        json=dict(
            document=_doc(text, title),
            base_draft_revision=draft_revision,
            expected_note_revision=note_revision,
            device_id="test",
            request_id=f"ck-{pid}-{n}",
        ),
        headers=HEADERS,
    )
    assert draft.status_code == 200, draft.text
    saved = client.post(
        base + "/commit",
        json=dict(
            checkpoint_id=draft.json()["checkpoint_id"],
            expected_note_revision=note_revision,
            request_id=f"save-{pid}-{n}",
        ),
        headers=HEADERS,
    )
    assert saved.status_code == 200, saved.text
    return pid, client.get(f"/api/v1/notebooks/pages/{pid}").json()


def test_study_guide_snapshots_page_as_own_source_and_links_job(tmp_path, clock):
    with TestClient(_app(tmp_path, clock), base_url="http://127.0.0.1") as client:
        wid = _workspace(client)
        pid, page = _page(client, wid)
        body = {"note_revision": page["note_revision"], "request_id": "guide-1"}

        estimate = client.post(
            f"/api/v1/notebooks/pages/{pid}/study-guide/estimate", json=body, headers=HEADERS
        )
        assert estimate.status_code == 200, estimate.text
        own = estimate.json()["page_source"]
        assert own["name"] == "Notebook page: Study"
        assert estimate.json()["characters"] > 0

        made = client.post(f"/api/v1/notebooks/pages/{pid}/study-guide", json=body, headers=HEADERS)
        assert made.status_code == 202, made.text
        item = made.json()
        assert item["page_id"] == pid and item["note_revision"] == page["note_revision"]
        # Retrying the same request returns the same job; no second guide is queued.
        again = client.post(
            f"/api/v1/notebooks/pages/{pid}/study-guide", json=body, headers=HEADERS
        ).json()
        assert again["job_id"] == item["job_id"]
        listed = client.get(f"/api/v1/notebooks/pages/{pid}/study-guides").json()["items"]
        assert [x["job_id"] for x in listed] == [item["job_id"]]

        kind, payload = _payload(client.app, item["job_id"])
        assert kind == "make_notes"
        assert payload["source_ids"] == [own["source_id"]]
        assert "owner's own notebook page" in payload["focus"]

        # The page snapshot is one source; the same words don't make a second copy.
        named = client.get(f"/api/v1/workspaces/{wid}/sources").json()["items"]
        assert sum(1 for s in named if s["name"] == "Notebook page: Study") == 1


def test_study_material_needs_the_saved_version_and_some_writing(tmp_path, clock):
    with TestClient(_app(tmp_path, clock), base_url="http://127.0.0.1") as client:
        wid = _workspace(client)
        pid, page = _page(client, wid, text="Too short")
        short = client.post(
            f"/api/v1/notebooks/pages/{pid}/study-guide",
            json={"note_revision": page["note_revision"], "request_id": "g"},
            headers=HEADERS,
        )
        assert short.status_code >= 400 and "a little more" in short.text, short.text

        pid, page = _page(client, wid, title="Longer")
        stale = client.post(
            f"/api/v1/notebooks/pages/{pid}/recall-questions",
            json={"note_revision": "not-this-one", "request_id": "r"},
            headers=HEADERS,
        )
        assert stale.status_code == 409, stale.text


def test_recall_questions_from_a_notebook_page_once_per_version(tmp_path, clock):
    with TestClient(_app(tmp_path, clock), base_url="http://127.0.0.1") as client:
        wid = _workspace(client)
        pid, page = _page(client, wid)
        made = client.post(
            f"/api/v1/notebooks/pages/{pid}/recall-questions",
            json={"note_revision": page["note_revision"], "request_id": "recall-1"},
            headers=HEADERS,
        )
        assert made.status_code == 202, made.text
        kind, payload = _payload(client.app, made.json()["job_id"])
        assert kind == "recall_proposals"
        assert payload["note"] == {
            "kind": "my_note",
            "id": pid,
            "revision": page["note_revision"],
        }


def test_old_checkpoints_are_pruned_but_recent_and_active_ones_stay(tmp_path, clock):
    app = _app(tmp_path, clock)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        wid = _workspace(client)
        pid = uuid.uuid4().hex
        base = f"/api/v1/workspaces/{wid}/notebooks/pages/{pid}"
        revision = 0
        for i in range(30):
            ck = client.put(
                base + "/draft",
                json=dict(
                    document=document(f"{TEXT} {i}"),
                    base_draft_revision=revision,
                    device_id="test",
                    request_id=f"ck-{i}",
                ),
                headers=HEADERS,
            )
            assert ck.status_code == 200, ck.text
            revision = ck.json()["draft_revision"]
        db = app.state.db

        def count():
            with db.read() as conn:
                return conn.execute(
                    "SELECT COUNT(*) FROM notebook_checkpoints WHERE page_id=?", (pid,)
                ).fetchone()[0]

        # Within the grace period nothing goes, however many there are.
        assert prune_checkpoints(db, clock.now()) == 0
        assert count() == 30
        removed = prune_checkpoints(db, clock.now() + timedelta(days=3), keep=5)
        assert removed == 25 and count() == 5
        with db.read() as conn:
            active = conn.execute(
                "SELECT checkpoint_id FROM notebook_drafts WHERE page_id=?", (pid,)
            ).fetchone()[0]
            assert conn.execute(
                "SELECT 1 FROM notebook_checkpoints WHERE id=?", (active,)
            ).fetchone()
        # The draft still commits after pruning.
        saved = client.post(
            base + "/commit", json=dict(checkpoint_id=active, request_id="save"), headers=HEADERS
        )
        assert saved.status_code == 200, saved.text
