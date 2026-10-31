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
        app = create_app(
            Settings(
                _env_file=None,
                data_dir=Path(directory),
                provider_mode="demo",
                allowed_hosts=["testserver"],
                companion_learning_enabled=True,
                companion_visual_enabled=True,
                companion_personal_enabled=True,
            ),
            clock=FrozenClock(datetime(2026, 10, 29, 4, tzinfo=UTC)),
        )
        agent_jobs.configure({})
        s = app.state.services
        ctx = s.identity.local_context()
        client = TestClient(app)
        workspace = s.workspaces.create(ctx, "Queues", "workspace")["id"]
        topic = s.maps.adopt_seed(ctx, workspace, "dsa", "map")["nodes"][0]["id"]
        with s.activities.db.write() as conn:
            conn.execute("UPDATE map_nodes SET title='Queues' WHERE id=?", (topic,))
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
            runs[item["id"]] = post(
                "/learning/activities",
                {
                    "workspace_id": workspace,
                    "thread_id": thread,
                    "topic_id": topic,
                    "kind": item["kind"],
                    "fixture_id": item["id"],
                    "request_id": item["id"],
                },
            )
        run = runs["queue-order"]
        hint = post(
            f"/learning/activities/{run['id']}/actions",
            {
                "action": {"type": "hint"},
                "expected_revision": 1,
                "request_id": "hint",
            },
        )
        submitted = post(
            f"/learning/activities/{run['id']}/actions",
            {
                "action": {"type": "submit", "value": "fifo"},
                "expected_revision": hint["revision"],
                "request_id": "answer",
            },
        )
        stuck = post(
            "/learning/stuck",
            {"thread_id": thread, "message": "The order is confusing.", "request_id": "stuck"},
        )
        chosen = post(
            f"/learning/stuck/{stuck['id']}/intervention",
            {
                "intervention": "new_example",
                "expected_revision": stuck["revision"],
                "request_id": "choose",
            },
        )
        source = s.sources.ingest(
            ctx,
            workspace,
            SourceInput(
                "markdown",
                "queues.md",
                b"# Queues\n\nA FIFO queue serves the oldest arrival first.\n",
            ),
            "source",
        )
        job = s.notes.make(ctx, workspace, [source.source_id], "note")

        async def drain():
            while await run_once(s.jobs, HANDLERS, "contract"):
                pass

        asyncio.run(drain())
        note = s.library.get_note(ctx, s.jobs.get(ctx, job.id).result["note_id"])
        overlay = post(
            f"/notes/{note['id']}/learning-overlays",
            {
                "revision_id": note["revision"],
                "anchor_key": "whole",
                "kind": "trap",
                "text": "FIFO serves the oldest arrival; compare this with the answer you tried.",
                "supporting_refs": [{"kind": "attempt", "id": submitted["attempt_id"]}],
                "request_id": "overlay",
            },
        )
        board = post(
            "/learning/boards",
            {
                "workspace_id": workspace,
                "thread_id": thread,
                "fixture_id": "request-path",
                "request_id": "board",
            },
        )
        board_frames = [board]
        for index in range(2):
            board = post(
                f"/learning/boards/{board['id']}/actions",
                {
                    "action": {"type": "next"},
                    "expected_revision": board["revision"],
                    "request_id": f"board-next-{index}",
                },
            )
            board_frames.append(board)
        mission_catalog = get("/learning/missions/catalog")
        missions = {}
        solutions = {
            "service-investigation": "scope",
            "design-under-constraints": "transaction",
            "challenge-the-explanation": "post",
        }

        def mission_action(current, action, catalog_id):
            return post(
                f"/learning/missions/{current['id']}/actions",
                {
                    "action": action,
                    "expected_revision": current["revision"],
                    "request_id": f"{catalog_id}-{current['revision']}",
                },
            )

        for entry in mission_catalog["items"]:
            key = entry["catalog_id"]
            mission = post(
                "/learning/missions",
                {
                    "workspace_id": workspace,
                    "thread_id": thread,
                    "catalog_id": key,
                    "request_id": f"mission-{key}",
                },
            )
            frames = [mission]
            mission = mission_action(
                mission,
                {"type": "choose", "choice_id": mission["checkpoint"]["choices"][0]["id"]},
                key,
            )
            frames.append(mission)
            task = mission["checkpoint"]["activity"]
            answered_task = post(
                f"/learning/activities/{task['id']}/actions",
                {
                    "action": {"type": "submit", "value": solutions[key]},
                    "expected_revision": task["revision"],
                    "request_id": f"{key}-answer",
                },
            )
            reviewed = get(f"/learning/missions/{mission['id']}")
            frames.append(reviewed)
            mission = mission_action(
                mission,
                {
                    "type": "submit_activity",
                    "checkpoint_id": mission["checkpoint"]["id"],
                    "activity_run_id": answered_task["id"],
                },
                key,
            )
            frames.append(mission)
            mission = mission_action(mission, {"type": "choose", "choice_id": "review"}, key)
            frames.append(mission)
            missions[key] = frames
        personal = post("/me/space", {"request_id": "personal"})
        goal = post(
            f"/workspaces/{personal['workspace_id']}/goals",
            {"title": "Read with more ease", "personal": True, "request_id": "goal"},
        )
        habit = post(
            "/me/habits",
            {
                "goal_id": goal["id"],
                "title": "Read one page",
                "cue": "After tea",
                "action": "Read one page",
                "obstacle": "Tired after work",
                "smaller_action": "Read one sentence",
                "support_mode": "listen",
                "review_on": None,
                "request_id": "habit",
            },
        )
        proposed_habit = habit
        habit = post(
            f"/me/habits/{habit['id']}/decision",
            {
                "decision": "accept",
                "expected_revision": habit["revision"],
                "request_id": "habit-accept",
            },
        )
        checkin = post(
            f"/me/habits/{habit['id']}/check-ins",
            {
                "outcome": "smaller",
                "note": "A tired day",
                "expected_revision": habit["revision"],
                "request_id": "habit-check",
            },
        )
        checked_habit = get(f"/me/habits/{habit['id']}")
        rehearsal = post(
            "/me/rehearsals",
            {
                "situation": "Ask for a clearer deadline",
                "desired_behavior": "State a concrete request",
                "counterpart_role": "A fictional colleague",
                "intensity": "gentle",
                "support_mode": "listen",
                "request_id": "rehearsal",
            },
        )
        memory = s.memory.remember(
            ctx, "preference", "Small examples help me get started.", [], "memory"
        )
        output = {
            "capabilities": get("/learning/companion-capabilities"),
            "catalog": catalog,
            "runs": runs,
            "hinted": hint,
            "submitted": submitted,
            "stuck": stuck,
            "intervention": chosen,
            "state": get(f"/threads/{thread}/learning-state"),
            "assistance": get(f"/map-nodes/{topic}/assistance"),
            "overlays": get(
                f"/notes/{note['id']}/learning-overlays?revision_id={note['revision']}"
            ),
            "skim": get(f"/notes/{note['id']}/skim?revision_id={note['revision']}"),
            "overlay": overlay,
            "skim_answer": post(
                f"/notes/{note['id']}/skim/reveal",
                {"revision_id": note["revision"], "request_id": "skim-reveal"},
            ),
            "boards": board_frames,
            "mission_catalog": mission_catalog,
            "missions": missions,
            "personal_space": personal,
            "personal_goal": goal,
            "habit_proposed": proposed_habit,
            "habit_active": habit,
            "habit_checkin": checkin,
            "habit_checked": checked_habit,
            "rehearsal": rehearsal,
            "memory_explanation": get(f"/memory/{memory['id']}/explanation"),
        }
        content = json.dumps(output, indent=2, sort_keys=True)
        # Stable synthetic IDs, including namespaced anchors, make regeneration reviewable.
        ids = list(dict.fromkeys(re.findall(r"[a-f0-9]{32}", content)))
        for index, value in enumerate(ids):
            content = content.replace(value, f"contract-{index + 1}")
        return content + "\n"


if __name__ == "__main__":
    OUT.write_text(record())
