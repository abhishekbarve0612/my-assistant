"""A topic's persisted board, prediction, mission, and later known-answer replay."""

import json

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from test_companion_learning_flow import action, post


@pytest.mark.parametrize("exposure,expected", [("hint", "guided"), ("reveal", "worked_example")])
def test_board_prediction_mission_restart_retains_help_without_dispatch(
    tmp_path, clock, exposure, expected
):
    from assistant.agent import jobs as agent_jobs
    from model_fakes import GatedModel

    app = create_app(
        Settings(
            data_dir=tmp_path,
            allowed_hosts=["testserver"],
            companion_learning_enabled=True,
            companion_visual_enabled=True,
        ),
        clock=clock,
    )
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Visual synthetic", "workspace")["id"]
    topic = s.maps.adopt_seed(ctx, workspace, "hld", "map")["nodes"][0]["id"]
    thread = s.learn.start(ctx, topic, "learn")["thread_id"]
    model = GatedModel(paid=True)
    agent_jobs.configure({"background": model, "conversation": model})
    try:
        with TestClient(app) as client:
            board = post(
                client,
                "/learning/boards",
                {
                    "workspace_id": workspace,
                    "thread_id": thread,
                    "fixture_id": "request-path",
                    "request_id": "board",
                },
            )

            def board_act(run, kind, request):
                return post(
                    client,
                    f"/learning/boards/{run['id']}/actions",
                    {
                        "action": {"type": kind},
                        "expected_revision": run["revision"],
                        "request_id": request,
                    },
                )

            stepped = board_act(board, "next", "next")
            assert "Application server" in json.dumps(stepped)
            stale = client.post(
                f"/api/v1/learning/boards/{board['id']}/actions",
                headers={"X-Assistant-Request": "1"},
                json={
                    "action": {"type": "restart"},
                    "expected_revision": board["revision"],
                    "request_id": "late-board-callback",
                },
            )
            assert stale.status_code == 409
            prediction = post(
                client,
                "/learning/activities",
                {
                    "workspace_id": workspace,
                    "topic_id": topic,
                    "thread_id": thread,
                    "kind": "predict",
                    "fixture_id": "request-count",
                    "request_id": "prediction",
                },
            )
            predicted = action(
                client, prediction, {"type": "submit", "value": 12}, "predict-answer"
            )
            assert predicted["feedback"]["outcome"] == "right"
            mission_body = {
                "workspace_id": workspace,
                "thread_id": thread,
                "catalog_id": "service-investigation",
                "request_id": "mission",
            }
            mission = post(client, "/learning/missions", mission_body)
            assert "solution" not in json.dumps(mission) and "debrief" not in mission

            def mission_act(run, value, request):
                return post(
                    client,
                    f"/learning/missions/{run['id']}/actions",
                    {
                        "action": value,
                        "expected_revision": run["revision"],
                        "request_id": request,
                    },
                )

            current = mission_act(mission, {"type": "choose", "choice_id": "inspect"}, "inspect")
            checkpoint = current["checkpoint"]
            helped = action(client, checkpoint["activity"], {"type": exposure}, "help")
            assert helped["hints"] or helped.get("revealed_answer")
            paused = mission_act(current, {"type": "pause"}, "pause")
        clock.advance(days=2)
        restarted = create_app(app.state.settings, clock=clock)
        with TestClient(restarted) as client:
            state = client.get(f"/api/v1/threads/{thread}/learning-state").json()
            assert state["mission"] == paused and state["board"] == stepped
            board_act(stepped, "restart", "board-restart")
            current = mission_act(paused, {"type": "resume"}, "resume")
            submitted = action(
                client, helped, {"type": "submit", "value": "scope"}, "mission-answer"
            )
            after = mission_act(
                current,
                {
                    "type": "submit_activity",
                    "checkpoint_id": checkpoint["id"],
                    "activity_run_id": submitted["id"],
                },
                "attach",
            )
            done = mission_act(after, {"type": "choose", "choice_id": "review"}, "finish")
            assert done["state"] == "completed"
            assert done["debrief"]["attempt_ids"] == [submitted["attempt_id"]]
            assert "fictional" in done["debrief"]["limitations"].lower()
            repeated = post(client, "/learning/missions", mission_body | {"request_id": "repeat"})
            repeated = mission_act(
                repeated, {"type": "choose", "choice_id": "inspect"}, "repeat-inspect"
            )
            replay_answer = action(
                client,
                repeated["checkpoint"]["activity"],
                {"type": "submit", "value": "scope"},
                "repeat-answer",
            )
            with restarted.state.db.read() as conn:
                contexts = {
                    row["attempt_id"]: row["assistance"]
                    for row in conn.execute(
                        "SELECT attempt_id, assistance FROM attempt_contexts "
                        "WHERE attempt_id IN (?,?)",
                        (submitted["attempt_id"], replay_answer["attempt_id"]),
                    ).fetchall()
                }
                assert contexts[submitted["attempt_id"]] == expected
                assert contexts[replay_answer["attempt_id"]] == "worked_example"
                assert conn.execute("SELECT count(*) FROM model_calls").fetchone()[0] == 0
                assert (
                    conn.execute(
                        "SELECT count(*) FROM jobs WHERE kind LIKE 'learning.activity%'"
                    ).fetchone()[0]
                    == 0
                )
            assert model.dispatches == 0
    finally:
        agent_jobs.configure({})
