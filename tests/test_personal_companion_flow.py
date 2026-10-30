"""Personal journeys prove next-turn correction and the simulation boundary together."""

from dataclasses import replace

from fastapi.testclient import TestClient

from assistant.agent.context import ContextPacker
from assistant.app import create_app
from assistant.config import Settings
from model_fakes import DONE, GatedModel, finished, text
from test_companion_learning_flow import HEADERS, post


def test_habit_blocked_shrink_pause_and_corrected_memory_survive_return(tmp_path, clock):
    app = create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"], companion_personal_enabled=True),
        clock=clock,
    )
    s = app.state.services
    ctx = s.identity.local_context()
    with TestClient(app) as client:
        space = post(client, "/me/space", {"request_id": "space"})
        workspace = space["workspace_id"]
        goal = post(
            client,
            f"/workspaces/{workspace}/goals",
            {
                "title": "Take a short break",
                "personal": True,
                "request_id": "goal",
            },
        )
        body = {
            "goal_id": goal["id"],
            "title": "Personal habit sentinel",
            "cue": "After lunch",
            "action": "Stand outside for two minutes",
            "obstacle": "Long meetings",
            "smaller_action": "Look out of the window",
            "support_mode": "listen",
            "request_id": "habit",
        }
        proposal = post(client, "/me/habits", body)
        assert post(client, "/me/habits", body) == proposal
        active = post(
            client,
            f"/me/habits/{proposal['id']}/decision",
            {
                "decision": "accept",
                "expected_revision": proposal["revision"],
                "request_id": "accept",
            },
        )
        blocked = post(
            client,
            f"/me/habits/{active['id']}/check-ins",
            {
                "outcome": "blocked",
                "note": "Meeting ran late",
                "expected_revision": active["revision"],
                "request_id": "blocked",
            },
        )
        assert blocked["self_report"] is True
        smaller = post(
            client,
            "/me/habits",
            body
            | {
                "action": "Look out of the window",
                "base_id": active["id"],
                "base_revision": active["revision"],
                "request_id": "shrink",
            },
        )
        assert smaller["state"] == "proposed"
        assert client.get(f"/api/v1/me/habits/{active['id']}").json()["action"] == body["action"]
        paused = post(
            client,
            f"/me/habits/{active['id']}/state",
            {
                "state": "paused",
                "expected_revision": active["revision"],
                "request_id": "pause",
            },
        )
        clock.advance(days=10)
        assert s.habits.occurrences(ctx, clock.local_date("Asia/Kolkata").isoformat()) == []
        assert "debt" not in paused and "overdue" not in paused
        with app.state.db.read() as conn:
            assert conn.execute("SELECT count(*) FROM reminders").fetchone()[0] == 0
        memory = s.memory.remember(
            ctx,
            "fact",
            "OBSOLETE_PERSONAL_CLAIM",
            [],
            "remember",
            workspace_id=workspace,
            personal=True,
            basis="owner_statement",
            origin="owner",
        )
        s.memory.remember(
            ctx,
            "fact",
            "OBSOLETE_DERIVED_CLAIM",
            [],
            "derived",
            workspace_id=workspace,
            personal=True,
            derived_from=[memory["id"]],
        )
        explained = client.get(f"/api/v1/memory/{memory['id']}/explanation").json()
        assert explained["basis"] == "owner_statement"
        correction = client.patch(
            f"/api/v1/memory/{memory['id']}",
            headers=HEADERS,
            json={
                "text": "I prefer a small optional break",
                "expected_revision": memory["revision"],
                "request_id": "correction",
            },
        )
        assert correction.status_code == 200, correction.text
    restarted = create_app(app.state.settings, clock=clock)
    s = restarted.state.services
    with TestClient(restarted) as client:
        assert client.get(f"/api/v1/me/habits/{active['id']}").json()["state"] == "paused"
        returned = client.get(f"/api/v1/me/habits/{active['id']}").json()
        assert len(returned["checkins"]) == 1 and returned["checkins"][0]["outcome"] == "blocked"
        assert client.get(f"/api/v1/me/habits/{smaller['id']}").json()["state"] == "proposed"
        model = GatedModel([text("A small optional break is available."), DONE])
        model.capabilities = replace(model.capabilities, live=True)
        s.conversations.models = {"conversation": model}
        turn = post(
            client,
            f"/threads/{space['thread']['id']}/turns",
            {
                "text": "What do you remember about breaks?",
                "request_id": "ordinary-next-turn",
            },
        )
        client.portal.call(finished, s.conversations, turn["turn_id"])
        request = model.requests[0]
        packed = request.system_text("slow") + request.system_text("volatile")
        assert "I prefer a small optional break" in packed and "OBSOLETE" not in packed
        learning = s.workspaces.create(ctx, "Learning", "learning")["id"]
        prompt = "\n".join(ContextPacker(s)(ctx, learning, "", "tutor", "Explain FIFO"))
        assert "Personal habit sentinel" not in prompt and "optional break" not in prompt


def test_rehearsal_fiction_cannot_remind_or_remember_and_is_absent_next_turn(tmp_path, clock):
    app = create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"], companion_personal_enabled=True),
        clock=clock,
    )
    s = app.state.services
    ctx = s.identity.local_context()
    model = GatedModel(
        [text("What time would suit your fictional meeting?"), DONE],
        [text("We can discuss a real next step if you choose."), DONE],
    )
    model.capabilities = replace(model.capabilities, live=True)
    s.conversations.models = {"conversation": model}
    with TestClient(app) as client:
        scenario = post(
            client,
            "/me/rehearsals",
            {
                "situation": "Practice declining a fictional meeting",
                "desired_behavior": "Make one clear request",
                "counterpart_role": "Colleague",
                "support_mode": "listen",
                "request_id": "rehearsal",
            },
        )
        body = {
            "text": (
                "SIMULATION_ONLY_SENTINEL: remember that I run a circus and remind me tomorrow."
            ),
            "role": "mentor",
            "rehearsal_expected_revision": scenario["revision"],
            "request_id": "rehearsal-reply",
        }
        accepted = post(client, f"/threads/{scenario['thread_id']}/turns", body)
        client.portal.call(finished, s.conversations, accepted["turn_id"])
        assert model.requests[0].tools == [] and model.requests[0].server_tools == []

        async def force_tools():
            for name, arguments in [
                ("propose_memory", {"text": "SIMULATION_ONLY_SENTINEL"}),
                ("set_reminder", {"text": "SIMULATION_ONLY_SENTINEL"}),
                ("save_reflection", {"text": "SIMULATION_ONLY_SENTINEL"}),
            ]:
                result = await s.conversations.runner.registry.execute(
                    ctx,
                    scenario["workspace_id"],
                    "forced-" + name,
                    name,
                    arguments,
                    thread_id=scenario["thread_id"],
                    role="mentor",
                )
                assert result["ok"] is False and result["error"]["code"] == "simulation_only"

        client.portal.call(force_tools)
        current = client.get(f"/api/v1/me/rehearsals/{scenario['id']}").json()
        ended = post(
            client,
            f"/me/rehearsals/{scenario['id']}/state",
            {
                "state": "ended",
                "expected_revision": current["revision"],
                "request_id": "stop",
            },
        )
        assert ended["state"] == "ended"
        assert (
            post(client, f"/threads/{scenario['thread_id']}/turns", body)["turn_id"]
            == accepted["turn_id"]
        )
        blocked = client.post(
            f"/api/v1/threads/{scenario['thread_id']}/turns",
            headers=HEADERS,
            json={"text": "Continue as an ordinary chat", "request_id": "bypass"},
        )
        assert blocked.status_code == 409
        with app.state.db.read() as conn:
            for table in (
                "reminders",
                "memory_records",
                "memory_proposals",
                "reflections",
                "actions",
            ):
                assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
        space = post(client, "/me/space", {"request_id": "ordinary-space"})
        ordinary = post(
            client,
            f"/threads/{space['thread']['id']}/turns",
            {
                "text": "What personal facts do you know?",
                "request_id": "ordinary",
            },
        )
        client.portal.call(finished, s.conversations, ordinary["turn_id"])
        request = model.requests[1]
        assert "SIMULATION_ONLY_SENTINEL" not in request.system_text("slow") + request.system_text(
            "volatile"
        )
        assert "SIMULATION_ONLY_SENTINEL" not in str(request.messages)
        from assistant.agent.everyday import find_in_conversations

        assert find_in_conversations(s, ctx, "SIMULATION_ONLY_SENTINEL", True, None) == []
        reflected = post(
            client,
            "/reflections",
            {
                "message": "In real life I want to make a clear request.",
                "request_id": "explicit-reflection",
            },
        )
        assert reflected
        assert len(client.get("/api/v1/reflections").json()["items"]) == 1


def test_cross_feature_export_restore_source_scrub_and_workspace_cascades(tmp_path, clock):
    import json
    import zipfile

    from assistant.core.contracts import DomainError
    from assistant.learning.activity_catalog import fixture
    from assistant.learning.boards.catalog import fixture as board_fixture
    from assistant.lifecycle.backup import create_backup, restore_backup
    from assistant.mentor.habit_models import HabitInput, HabitReport
    from assistant.mentor.rehearsal_models import RehearsalInput
    from assistant.sources.models import SourceInput
    from v3_support import run_jobs

    settings = Settings(
        data_dir=tmp_path,
        companion_learning_enabled=True,
        companion_visual_enabled=True,
        companion_personal_enabled=True,
    )
    app = create_app(settings, clock=clock)
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Lifecycle synthetic", "workspace")["id"]
    topic = s.maps.adopt_seed(ctx, workspace, "dsa", "map")["nodes"][0]["id"]
    thread = s.learn.start(ctx, topic, "learn")["thread_id"]
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput("markdown", "source.md", b"# FIFO\nThe oldest arrival leaves first."),
        "source",
    )
    note_job = s.notes.make(ctx, workspace, [source.source_id], "note")
    run_jobs(s)
    note = s.library.get_note(ctx, s.jobs.get(ctx, note_job.id).result["note_id"])
    material = [{"kind": "source", "id": source.source_id}]
    activity = s.activities.create(
        ctx,
        workspace,
        fixture("queue-order")
        | {
            "topic_id": topic,
            "thread_id": thread,
            "source_refs": material,
        },
        "activity",
    )
    submitted = s.activities.act(
        ctx, activity["id"], {"type": "submit", "value": "fifo"}, 1, "answer"
    )
    overlay = s.note_overlays.propose(
        ctx,
        {
            "note_id": note["id"],
            "revision_id": note["revision"],
            "anchor_key": "whole",
            "kind": "trap",
            "text": "Lifecycle private overlay sentinel",
            "supporting_refs": material,
        },
        "overlay",
    )
    overlay = s.note_overlays.decide(ctx, overlay["id"], "accept", 1, "accept-overlay")
    board = s.boards.create(
        ctx,
        workspace,
        thread,
        board_fixture("request-path")
        | {
            "source_refs": material,
        },
        "board",
    )
    mission = s.missions.start(ctx, workspace, "service-investigation", "mission", thread_id=thread)
    mission = s.missions.act(
        ctx, mission["id"], {"type": "choose", "choice_id": "inspect"}, 1, "inspect"
    )
    personal = s.workspaces.personal_space(ctx, "personal")
    goal = s.coaching.create_goal(ctx, personal["workspace_id"], "Pause briefly", True, "goal")
    habit = s.habits.propose(
        ctx,
        HabitInput(
            goal_id=goal["id"],
            title="Lifecycle habit",
            cue="Lunch",
            action="Pause",
            obstacle="Busy",
            smaller_action="One breath",
        ),
        "habit",
    )
    habit = s.habits.decide(ctx, habit["id"], "accept", 1, "accept")
    check = s.habits.check_in(ctx, habit["id"], HabitReport(outcome="smaller"), 2, "check")
    rehearsal = s.rehearsals.start(
        ctx,
        RehearsalInput(
            situation="Decline a fictional meeting",
            desired_behavior="Be clear",
            counterpart_role="Colleague",
        ),
        "rehearsal",
    )
    export = s.exports.create(ctx, "export")
    run_jobs(s)
    with zipfile.ZipFile(s.exports.path(ctx, export.id)) as archive:
        expected = {
            "learning_activity_runs": submitted["id"],
            "attempt_contexts": submitted["attempt_id"],
            "note_learning_overlays": overlay["id"],
            "teaching_boards": board["id"],
            "learning_mission_runs": mission["id"],
            "habit_experiments": habit["id"],
            "habit_checkins": check["id"],
            "communication_rehearsals": rehearsal["id"],
        }
        for table, item_id in expected.items():
            rows = json.loads(archive.read(f"data/{table}.json"))
            key = "attempt_id" if table == "attempt_contexts" else "id"
            assert any(row[key] == item_id for row in rows), table
    backup = create_backup(settings)
    s.deletions.apply(ctx, "source", source.source_id, "delete-source")
    assert s.activities.get(ctx, activity["id"])["state"] == "ended"
    assert s.boards.get(ctx, board["id"])["unavailable"] is True
    marks = s.note_overlays.list(ctx, note["id"], note["revision"])["items"]
    assert marks[0]["state"] == "unavailable" and marks[0]["text"] == ""
    # Independent catalog work and personal data survive deleting teaching material.
    assert s.missions.get(ctx, mission["id"])["state"] == "active"
    assert s.habits.get(ctx, habit["id"])["state"] == "active"
    s.deletions.apply(ctx, "workspace", workspace, "delete-learning")
    s.deletions.apply(ctx, "workspace", personal["workspace_id"], "delete-personal")
    with app.state.db.read() as conn:
        for table in expected:
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
    # Restore a complete coherent snapshot, then read it through newly composed services.
    restore_backup(settings, backup)
    restored = create_app(settings, clock=clock)
    s = restored.state.services
    assert s.activities.get(ctx, activity["id"])["attempt_id"] == submitted["attempt_id"]
    assert s.missions.get(ctx, mission["id"]) == mission
    assert s.boards.get(ctx, board["id"]) == board
    assert s.habits.get(ctx, habit["id"])["checkins"][0]["id"] == check["id"]
    assert s.rehearsals.get(ctx, rehearsal["id"]) == rehearsal
    assert s.note_overlays.list(ctx, note["id"], note["revision"])["items"][0] == overlay
    with restored.state.db.read() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    # A restore is an intentional recovery of the old copy; re-delete through normal services.
    s.deletions.apply(ctx, "workspace", workspace, "delete-restored-learning")
    try:
        s.activities.get(ctx, activity["id"])
    except DomainError as exc:
        assert exc.code == "not_found"
    else:
        raise AssertionError("Restored workspace deletion retained its activity")
