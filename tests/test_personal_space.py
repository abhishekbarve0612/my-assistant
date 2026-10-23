import pytest

from assistant.coaching.service import CoachingService
from assistant.core.contracts import DomainError
from assistant.mentor.service import MentorService
from assistant.workspaces.service import WorkspaceService


def test_personal_space_is_stable_owner_scoped_and_hidden(db, clock, owner, other_owner):
    service = WorkspaceService(db, clock)
    first = service.personal_space(owner, "personal-1")
    again = service.personal_space(owner, "personal-2")
    assert first == again
    assert first["thread"]["role"] == "mentor"
    assert first["workspace_id"] not in {w["id"] for w in service.list(owner)}
    assert (
        service.personal_space(other_owner, "personal-3")["workspace_id"] != first["workspace_id"]
    )
    with pytest.raises(DomainError):
        service.get(other_owner, first["workspace_id"])
    with pytest.raises(DomainError):
        service.create_thread(owner, first["workspace_id"], "Tutor", "tutor", "bad-role")


def test_accepted_suggestion_can_be_completed(db, clock, owner):
    from assistant import features  # register real goal and acceptance ports

    assert features
    service = WorkspaceService(db, clock)
    space = service.personal_space(owner, "space")
    coach = CoachingService(db, clock)
    goal = coach.create_goal(owner, space["workspace_id"], "Walk", True, "goal")
    mentor = MentorService(db, clock)
    mentor.add_practice(owner, goal["id"], "Walk outside", 10, "Stand outside", 1, "practice")
    suggestion = mentor.suggest(owner, "2026-10-22")[0]
    accepted = mentor.decide(owner, suggestion.id, "accept", "accept")
    assert accepted["action_id"]
    completed = mentor.decide(owner, suggestion.id, "done", "done")
    assert completed["state"] == "done"
    action = coach.list_actions(owner, space["workspace_id"])[0]
    assert action["state"] == "completed"
    assert mentor.decide(owner, suggestion.id, "done", "done") == completed


def test_legacy_mentor_learning_context_stays_nonpersonal(db, clock, owner):
    from types import SimpleNamespace

    from assistant.agent.context import ContextPacker
    from assistant.continuity.memory import MemoryService
    from assistant.continuity.profile import ProfileService
    from assistant.continuity.service import ContinuityService

    profiles = ProfileService(db, clock)
    profiles.update(owner, {"routine": {"lunch": "13:00"}}, "initial", "profile")
    MentorService(db, clock).reflect(owner, "Personal reflection", "reflection")
    MemoryService(db, clock).remember(owner, "fact", "Personal fact", [], "memory", personal=True)
    continuity = ContinuityService(db, clock)
    services = SimpleNamespace(
        workspaces=WorkspaceService(db, clock),
        continuity=continuity,
        coaching=CoachingService(db, clock),
    )
    pack = ContextPacker(services).pack(owner, "workspace-a", "mentor", "")
    assert pack["reflections"] == []
    assert not any(m["personal"] for m in pack["memory"])
    assert "routine" not in pack["profile"]
    space = services.workspaces.personal_space(owner, "space")
    pack = ContextPacker(services).pack(owner, space["workspace_id"], "mentor", "")
    assert pack["profile"]["routine"] == {"lunch": "13:00"}
    assert pack["reflections"][0]["summary"] == "Personal reflection"


def test_me_routes_keep_timed_todo_in_personal_space(tmp_path):
    from fastapi.testclient import TestClient

    from assistant.app import create_app
    from assistant.config import Settings

    app = create_app(Settings(data_dir=tmp_path))
    headers = {"X-Assistant-Request": "1"}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/v1/me/space").json() == {"space": None}
        space = client.post(
            "/api/v1/me/space", headers=headers, json={"request_id": "space"}
        ).json()
        response = client.post(
            "/api/v1/me/todos",
            headers=headers,
            json={"title": "Go outside", "due_local": "2026-10-22T18:00", "request_id": "todo"},
        )
        assert response.status_code == 201, response.text
        todo = response.json()
        assert todo["workspace_id"] == space["workspace_id"]
        assert todo["personal"] is True
        assert todo["state"] == "accepted"
        assert todo["due_at"] is not None
        assert client.get("/api/v1/workspaces").json()["items"] == []
        assert (
            client.post(
                "/api/v1/me/todos",
                headers=headers,
                json={"title": "Go outside", "due_local": "2026-10-22T18:00", "request_id": "todo"},
            ).json()["id"]
            == todo["id"]
        )


def test_refresh_suggestions_accounts_for_new_and_paused_practices(db, clock, owner):
    from assistant import features

    assert features
    space = WorkspaceService(db, clock).personal_space(owner, "space")
    goal = CoachingService(db, clock).create_goal(
        owner, space["workspace_id"], "Calm", True, "goal"
    )
    mentor = MentorService(db, clock)
    first = mentor.add_practice(owner, goal["id"], "Breathe", 5, "One breath", 1, "first")
    assert len(mentor.suggest(owner, "2026-10-22")) == 1
    mentor.add_practice(owner, goal["id"], "Walk", 5, "Stand", 1, "second")
    assert len(mentor.suggest(owner, "2026-10-22")) == 2
    mentor.pause_practice(owner, first["id"], "pause")
    suggestions = mentor.suggest(owner, "2026-10-22")
    assert len(suggestions) == 1
    assert suggestions[0].text == "Walk"
