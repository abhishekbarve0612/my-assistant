"""Record companion responses in an isolated demo database; never use owner data or a model."""

import asyncio
import json
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.sources.models import SourceInput

OUT = Path(__file__).resolve().parents[1] / "web/src/api/__fixtures__/companion-contract.json"
HEADERS = {"X-Assistant-Request": "1"}


def record():
    with tempfile.TemporaryDirectory(prefix="companion-contract-") as directory:
        app = create_app(Settings(_env_file=None, data_dir=Path(directory), provider_mode="demo",
                                  allowed_hosts=["testserver"], companion_learning_enabled=True),
                         clock=FrozenClock(datetime(2026, 10, 29, 4, tzinfo=UTC)))
        agent_jobs.configure({})
        s = app.state.services
        ctx = s.identity.local_context()
        client = TestClient(app)
        workspace = s.workspaces.create(ctx, "Queues", "workspace")["id"]
        topic = s.maps.adopt_seed(ctx, workspace, "dsa", "map")["nodes"][0]["id"]
        session = s.learn.start(ctx, topic, "learn")
        thread = session["thread_id"]

        def get(path):
            response = client.get(f"/api/v1{path}")
            assert response.status_code == 200, response.text
            return response.json()

        def post(path, body):
            response = client.post(f"/api/v1{path}", json=body, headers=HEADERS)
            assert response.status_code in {200, 201}, response.text
            return response.json()

        runs = {}
        catalog = get("/learning/activity-catalog")
        for item in catalog["items"]:
            runs[item["id"]] = post("/learning/activities", {
                "workspace_id": workspace, "thread_id": thread, "topic_id": topic,
                "kind": item["kind"], "fixture_id": item["id"], "request_id": item["id"],
            })
        run = runs["queue-order"]
        hint = post(f"/learning/activities/{run['id']}/actions", {
            "action": {"type": "hint"}, "expected_revision": 1, "request_id": "hint",
        })
        submitted = post(f"/learning/activities/{run['id']}/actions", {
            "action": {"type": "submit", "value": "fifo"}, "expected_revision": hint["revision"],
            "request_id": "answer",
        })
        stuck = post("/learning/stuck", {"thread_id": thread, "message": "The order is confusing.",
                                         "request_id": "stuck"})
        chosen = post(f"/learning/stuck/{stuck['id']}/intervention", {
            "intervention": "new_example", "expected_revision": stuck["revision"], "request_id": "choose",
        })
        source = s.sources.ingest(ctx, workspace, SourceInput("markdown", "queues.md",
            b"# Queues\n\nA FIFO queue serves the oldest arrival first.\n"), "source")
        job = s.notes.make(ctx, workspace, [source.source_id], "note")

        async def drain():
            while await run_once(s.jobs, HANDLERS, "contract"):
                pass

        asyncio.run(drain())
        note = s.library.get_note(ctx, s.jobs.get(ctx, job.id).result["note_id"])
        overlay = post(f"/notes/{note['id']}/learning-overlays", {
            "revision_id": note["revision"], "anchor_key": "whole", "kind": "trap",
            "text": "FIFO serves the oldest arrival; compare this with the answer you tried.",
            "supporting_refs": [{"kind": "attempt", "id": submitted["attempt_id"]}],
            "request_id": "overlay",
        })
        output = {"capabilities": get("/learning/companion-capabilities"), "catalog": catalog,
                  "runs": runs, "hinted": hint, "submitted": submitted, "stuck": stuck,
                  "intervention": chosen, "state": get(f"/threads/{thread}/learning-state"),
                  "assistance": get(f"/map-nodes/{topic}/assistance"),
                  "overlays": get(f"/notes/{note['id']}/learning-overlays?revision_id={note['revision']}"),
                  "skim": get(f"/notes/{note['id']}/skim?revision_id={note['revision']}"), "overlay": overlay}
        content = json.dumps(output, indent=2, sort_keys=True)
        # Stable synthetic IDs, including namespaced anchors, make regeneration reviewable.
        ids = list(dict.fromkeys(re.findall(r"[a-f0-9]{32}", content)))
        for index, value in enumerate(ids):
            content = content.replace(value, f"contract-{index + 1}")
        return content + "\n"


if __name__ == "__main__":
    OUT.write_text(record())
