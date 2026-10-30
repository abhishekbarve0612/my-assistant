import json

import pytest

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.learning.boards.models import SceneSpec


@pytest.fixture
def board_setup(tmp_path, clock):
    app = create_app(
        Settings(data_dir=tmp_path, companion_learning_enabled=True, companion_visual_enabled=True),
        clock=clock,
    )
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Visual", "ws")["id"]
    topic = s.maps.adopt_seed(ctx, workspace, "dsa", "map")["nodes"][0]["id"]
    thread = s.learn.start(ctx, topic, "learn")["thread_id"]
    return s, ctx, workspace, thread


def scene(**changes):
    return {
        "version": 1,
        "title": "A request",
        "nodes": [
            {"id": "a", "label": "Browser", "x": 100, "y": 100},
            {"id": "b", "label": "Server", "x": 500, "y": 300},
        ],
        "edges": [{"id": "ab", "from_id": "a", "to_id": "b", "label": "request"}],
        "steps": [
            {"caption": "Start at the browser", "visible": ["a"]},
            {"caption": "The server receives the request", "visible": ["a", "b", "ab"]},
        ],
        **changes,
    }


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1, 1001])
def test_scene_coordinates_are_finite_and_bounded(bad):
    value = scene()
    value["nodes"][0]["x"] = bad
    with pytest.raises(ValueError):
        SceneSpec.model_validate(value)


def test_scene_rejects_unknown_ids_duplicate_nodes_and_extra_code():
    for update in (
        {"nodes": [scene()["nodes"][0]] * 2},
        {"edges": [{"id": "ab", "from_id": "a", "to_id": "missing"}]},
        {"svg": "<script>bad()</script>"},
    ):
        with pytest.raises(ValueError):
            SceneSpec.model_validate(scene(**update))


def test_steps_are_private_until_persisted_and_marks_are_separate(board_setup):
    s, ctx, workspace, thread = board_setup
    run = s.boards.create(ctx, workspace, thread, scene(), "board")
    assert "Server" not in json.dumps(run) and run["step_count"] == 2
    next_step = s.boards.act(ctx, run["id"], {"type": "next"}, 1, "next")
    assert "Server" in json.dumps(next_step)
    marked = s.boards.act(
        ctx,
        run["id"],
        {"type": "label", "node_id": "b", "text": "My server"},
        next_step["revision"],
        "label",
    )
    assert marked["nodes"][1]["label"] == "Server"
    assert marked["marks"]["labels"] == {"b": "My server"}
    assert s.boards.act(ctx, run["id"], {"type": "next"}, 1, "next") == next_step
    with pytest.raises(DomainError):
        s.boards.act(ctx, run["id"], {"type": "clear_marks"}, 1, "stale")


def test_restart_does_not_reset_known_answer_exposure(board_setup):
    s, ctx, workspace, thread = board_setup
    activity = s.activities.request(
        ctx, workspace, "choose", "activity", fixture_id="queue-order", thread_id=thread
    )
    board = s.boards.create(ctx, workspace, thread, scene(activity_run_id=activity["id"]), "board")
    board = s.boards.act(ctx, board["id"], {"type": "next"}, 1, "next")
    s.boards.act(ctx, board["id"], {"type": "restart"}, board["revision"], "restart")
    attempt = s.activities.act(
        ctx, activity["id"], {"type": "submit", "value": "fifo"}, 1, "answer"
    )
    with s.boards.db.read() as conn:
        assert (
            conn.execute(
                "SELECT assistance FROM attempt_contexts WHERE attempt_id = ?",
                (attempt["attempt_id"],),
            ).fetchone()[0]
            != "independent"
        )


def test_board_scope_and_workspace_cascade(board_setup):
    s, ctx, workspace, thread = board_setup
    other = s.workspaces.create(ctx, "Other", "other")["id"]
    with pytest.raises(DomainError):
        s.boards.create(ctx, other, thread, scene(), "cross")
    board = s.boards.create(ctx, workspace, thread, scene(), "board")
    s.deletions.apply(ctx, "workspace", workspace, "delete")
    with pytest.raises(DomainError):
        s.boards.get(ctx, board["id"])
