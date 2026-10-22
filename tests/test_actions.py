from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService, parse_command
from assistant.config import Settings
from assistant.core.contracts import DomainError

HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def coaching(db, clock):
    return CoachingService(db, clock)


@pytest.fixture
def goal(coaching, owner):
    return coaching.create_goal(owner, "workspace-a", "Learn Java concurrency", False, "g1")


def draft(goal_id, **overrides) -> ActionDraft:
    fields = {
        "kind": "suggestion",
        "goal_id": goal_id,
        "title": "Read the locks guide",
        "reason": "You asked about ReentrantLock yesterday",
        "minutes": 20,
        "finish_condition": "You can explain lock fairness in two sentences",
        "smaller_version": "Read only the fairness section",
        "origin_message_id": None,
    }
    return ActionDraft(**{**fields, **overrides})


def test_exploratory_ideas_stay_suggestions(coaching, owner, goal):
    idea = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    assert idea["state"] == "suggested"
    commitment = coaching.propose(owner, "workspace-a", draft(goal["id"], kind="commitment"), "a2")
    assert commitment["state"] == "suggested"  # even a commitment waits for the owner


def test_acceptance_needs_an_explicit_transition(coaching, owner, goal):
    idea = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    accepted = coaching.transition(owner, idea["id"], "accepted", idea["revision"], "t1")
    assert accepted["state"] == "accepted"
    assert accepted["revision"] != idea["revision"]
    with pytest.raises(DomainError) as err:
        coaching.transition(owner, idea["id"], "in_progress", idea["revision"], "t2")
    assert err.value.code == "stale_revision"


def test_completed_is_not_execution_checked(coaching, owner, goal):
    action = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    action = coaching.transition(owner, action["id"], "accepted", action["revision"], "t1")
    done = coaching.transition(owner, action["id"], "completed", action["revision"], "t2")
    assert done["state"] == "completed"
    assert done["evidence"] is None  # completing a task proves nothing about the skill
    with pytest.raises(DomainError) as err:
        coaching.transition(owner, action["id"], "execution_checked", done["revision"], "t3")
    assert err.value.code == "invalid"


def test_invalid_transitions_are_refused(coaching, owner, goal):
    idea = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    with pytest.raises(DomainError) as err:
        coaching.transition(owner, idea["id"], "completed", idea["revision"], "t1")
    assert err.value.code == "conflict"
    dropped = coaching.transition(owner, idea["id"], "dropped", idea["revision"], "t2")
    with pytest.raises(DomainError):
        coaching.transition(owner, idea["id"], "accepted", dropped["revision"], "t3")


def test_owner_can_correct_while_accepting(coaching, owner, goal):
    idea = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    accepted = coaching.transition(
        owner, idea["id"], "accepted", idea["revision"], "t1", changes={"minutes": 10}
    )
    assert accepted["minutes"] == 10
    assert accepted["title"] == idea["title"]
    with pytest.raises(DomainError) as err:
        coaching.transition(
            owner, idea["id"], "in_progress", accepted["revision"], "t2", changes={"minutes": 5}
        )
    assert err.value.code == "invalid"


def test_deferral_takes_an_explicit_date_or_none(coaching, owner, goal):
    action = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    action = coaching.transition(owner, action["id"], "accepted", action["revision"], "t1")
    later = coaching.transition(
        owner, action["id"], "deferred", action["revision"], "t2", deferred_until="2026-10-25"
    )
    assert later["deferred_until"] == "2026-10-25"
    back = coaching.transition(owner, action["id"], "accepted", later["revision"], "t3")
    someday = coaching.transition(owner, action["id"], "deferred", back["revision"], "t4")
    assert someday["deferred_until"] is None
    with pytest.raises(DomainError):
        coaching.transition(
            owner, action["id"], "accepted", someday["revision"], "t5", deferred_until="soon"
        )


def test_todo_needs_no_goal_and_keeps_its_due_time(coaching, owner):
    due = datetime(2026, 10, 23, 12, 30, tzinfo=UTC)
    todo = coaching.create(
        owner,
        "workspace-a",
        ActionDraft(
            kind="todo",
            goal_id=None,
            title="Pay the electricity bill",
            reason="",
            minutes=5,
            finish_condition="",
            smaller_version=None,
            origin_message_id=None,
            due_at=due,
        ),
        "todo1",
    )
    assert todo["kind"] == "todo"
    assert todo["goal_id"] is None
    assert todo["state"] == "accepted"  # the owner wrote it, so it is already theirs
    assert todo["personal"] is True
    assert datetime.fromisoformat(todo["due_at"]) == due


def test_proposals_need_reason_finish_condition_and_a_valid_goal(coaching, owner, goal):
    for bad in (
        draft(goal["id"], reason=" "),
        draft(goal["id"], finish_condition=""),
        draft("no-such-goal"),
        draft(None),
        draft(goal["id"], minutes=0),
        draft(goal["id"], kind="wish"),
    ):
        with pytest.raises(DomainError) as err:
            coaching.propose(owner, "workspace-a", bad, f"bad-{id(bad)}")
        assert err.value.code == "invalid"


def test_paused_goal_takes_no_new_actions(coaching, owner, goal):
    coaching.transition_goal(owner, goal["id"], "paused", goal["revision"], "gp")
    with pytest.raises(DomainError) as err:
        coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    assert err.value.code == "invalid"


def test_other_owner_cannot_see_or_change_actions(coaching, owner, other_owner, goal):
    action = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    with pytest.raises(DomainError) as err:
        coaching.transition(other_owner, action["id"], "accepted", action["revision"], "x1")
    assert err.value.code == "not_found"
    with pytest.raises(DomainError):
        coaching.propose(other_owner, "workspace-a", draft(goal["id"]), "x2")
    assert coaching.list_actions(other_owner, "workspace-b") == []


def test_repeated_requests_make_one_action(coaching, owner, goal):
    first = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    again = coaching.propose(owner, "workspace-a", draft(goal["id"]), "a1")
    assert first == again
    assert len(coaching.list_actions(owner, "workspace-a")) == 1


def test_shrink_switches_to_the_smaller_version(coaching, owner, goal):
    action = coaching.propose(owner, "workspace-a", draft(goal["id"], smaller_minutes=5), "a1")
    smaller = coaching.shrink(owner, action["id"], action["revision"], "s1")
    assert smaller["title"] == "Read only the fairness section"
    assert smaller["minutes"] == 5
    assert smaller["smaller_version"] is None
    with pytest.raises(DomainError):
        coaching.shrink(owner, action["id"], smaller["revision"], "s2")


def test_unavailable_reference_is_marked_not_dropped(coaching, owner, goal):
    refs = [{"kind": "source", "id": "s1"}, {"kind": "note", "id": "n1"}]
    action = coaching.propose(owner, "workspace-a", draft(goal["id"], refs=refs), "a1")
    assert coaching.mark_reference_unavailable(owner, "source", "s1") == 1
    refreshed = coaching.get_action(owner, action["id"])
    assert refreshed["refs"] == [
        {"kind": "source", "id": "s1", "unavailable": True},
        {"kind": "note", "id": "n1"},
    ]


def test_canonical_commands():
    assert parse_command("/done abc123") == {"state": "completed", "action_id": "abc123"}
    assert parse_command("  /drop abc123 ") == {"state": "dropped", "action_id": "abc123"}
    assert parse_command("/accept abc123") == {"state": "accepted", "action_id": "abc123"}
    assert parse_command("I'm done with abc123") is None
    assert parse_command("/done") is None


def test_action_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        ).json()
        base = f"/api/v1/workspaces/{workspace['id']}"
        goal = client.post(
            f"{base}/goals", json={"title": "Concurrency", "request_id": "g1"}, headers=HEADERS
        )
        assert goal.status_code == 201
        assert client.get(f"{base}/goals").json()["items"][0]["title"] == "Concurrency"
        todo = client.post(
            f"{base}/actions",
            json={
                "kind": "todo",
                "title": "Renew passport",
                "due_at": "2026-10-30T04:30:00Z",
                "request_id": "a1",
            },
            headers=HEADERS,
        )
        assert todo.status_code == 201
        todo = todo.json()
        done = client.post(
            f"/api/v1/actions/{todo['id']}/transitions",
            json={"state": "completed", "expected_revision": todo["revision"], "request_id": "t1"},
            headers=HEADERS,
        )
        assert done.status_code == 200
        stale = client.post(
            f"/api/v1/actions/{todo['id']}/transitions",
            json={"state": "dropped", "expected_revision": todo["revision"], "request_id": "t2"},
            headers=HEADERS,
        )
        assert stale.status_code == 409
        listed = client.get(f"{base}/actions", params={"state": "completed"}).json()["items"]
        assert [a["id"] for a in listed] == [todo["id"]]
        bad = client.post(
            f"{base}/actions",
            json={"kind": "suggestion", "title": "x", "request_id": "a2"},
            headers=HEADERS,
        )
        assert bad.status_code == 422


def test_open_actions_for_bookmarks(db, coaching, owner, other_owner, goal):
    from assistant.coaching.service import action_ref_available, open_actions

    started = coaching.create(owner, "workspace-a", draft(goal["id"], title="Started"), "c1")
    coaching.transition(owner, started["id"], "in_progress", started["revision"], "t1")
    waiting = coaching.create(owner, "workspace-a", draft(goal["id"], title="Waiting"), "c2")
    coaching.propose(owner, "workspace-a", draft(goal["id"], title="Only an idea"), "c3")
    with db.read() as conn:
        assert [a["title"] for a in open_actions(conn, owner, "workspace-a")] == [
            "Started",
            "Waiting",
        ]
        assert action_ref_available(conn, owner, {"kind": "action", "id": waiting["id"]})
        assert not action_ref_available(conn, other_owner, {"kind": "action", "id": waiting["id"]})
