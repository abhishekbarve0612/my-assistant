import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.continuity.memory import MemoryService
from assistant.continuity.profile import INITIAL_REVISION, ProfileService
from assistant.continuity.service import ContinuityService
from assistant.core.contracts import DomainError
from assistant.mentor import ports
from assistant.mentor.service import CARE_RESPONSE, MentorService

HEADERS = {"X-Assistant-Request": "1"}
THURSDAY = "2026-10-22"
SATURDAY = "2026-10-24"


@pytest.fixture(autouse=True)
def fake_goals():
    """The app wires the mentor to coaching's goals; these tests use stand-in goal IDs."""
    saved = ports._personal_goals, ports._accept_suggestion
    ports.register_personal_goals(
        lambda conn, ctx: [{"id": g, "state": "active"} for g in ("goal-move", "goal-calm")]
    )
    ports.register_accept_suggestion(None)
    yield
    ports.register_personal_goals(saved[0])
    ports.register_accept_suggestion(saved[1])


@pytest.fixture
def mentor(db, clock):
    return MentorService(db, clock)


@pytest.fixture
def routine_profile(db, clock, owner):
    ProfileService(db, clock).update(
        owner,
        {
            "work_hours": {
                "thu": {"start": "09:30", "end": "13:30"},
                "sat": None,
            },
            "routine": {"lunch": "13:00-13:45", "sleep": "23:00", "evening": "after the gym"},
        },
        INITIAL_REVISION,
        "profile-1",
    )


def times(nudges, kind):
    return [n["local_time"] for n in nudges if n["kind"] == kind]


def enable(mentor, owner, kind, schedule=None, request_id=None):
    return mentor.configure(owner, kind, True, schedule or {}, request_id or f"cfg-{kind}")


def test_every_nudge_type_starts_off(mentor, owner, routine_profile):
    items = mentor.routine(owner)
    assert {i.kind for i in items} == {"eye_break", "stretch", "lunch", "wind_down"}
    assert not any(i.enabled for i in items)
    assert mentor.nudges(owner, THURSDAY) == []


def test_interval_nudges_stay_inside_work_hours_and_skip_lunch(mentor, owner, routine_profile):
    enable(mentor, owner, "eye_break", {"every_minutes": 60})
    nudges = mentor.nudges(owner, THURSDAY)
    # 13:30 is the end of work, and 13:00-13:45 is lunch.
    assert times(nudges, "eye_break") == ["10:30", "11:30", "12:30"]
    assert nudges[0]["at"] == "2026-10-22T05:00:00+00:00"  # 10:30 in Asia/Kolkata


def test_a_day_without_work_hours_gets_no_work_hour_nudges(mentor, owner, routine_profile):
    enable(mentor, owner, "eye_break")
    enable(mentor, owner, "stretch")
    enable(mentor, owner, "lunch")
    nudges = mentor.nudges(owner, SATURDAY)
    assert times(nudges, "eye_break") == [] and times(nudges, "stretch") == []
    assert times(nudges, "lunch") == ["13:00"]  # anchors still apply on a day off


def test_anchored_nudges_respect_quiet_hours(mentor, owner, routine_profile):
    enable(mentor, owner, "wind_down", {"minutes_before": 45})
    assert times(mentor.nudges(owner, THURSDAY), "wind_down") == []  # 22:15 is quiet time
    mentor.configure(owner, "wind_down", True, {"minutes_before": 90}, "cfg-2")
    assert times(mentor.nudges(owner, THURSDAY), "wind_down") == ["21:30"]


def test_a_text_anchor_has_no_time_so_it_makes_no_nudge(mentor, owner, routine_profile):
    mentor.configure(owner, "custom", True, {"title": "Stretch", "anchor": "evening"}, "c1")
    assert times(mentor.nudges(owner, THURSDAY), "custom") == []


def test_types_can_be_turned_off_again(mentor, owner, routine_profile):
    enable(mentor, owner, "eye_break")
    mentor.configure(owner, "eye_break", False, {}, "off")
    assert mentor.nudges(owner, THURSDAY) == []
    with pytest.raises(DomainError):
        mentor.configure(owner, "eye_break", True, {"every_minutes": 2}, "bad")


def test_suggestions_come_only_from_chosen_practices_with_a_smaller_version(mentor, owner):
    assert mentor.suggest(owner, THURSDAY) == []
    walk = mentor.add_practice(
        owner, "goal-move", "A 15-minute walk", 15, "Walk to the end of the street", 3, "p1"
    )
    suggestions = mentor.suggest(owner, THURSDAY)
    assert [(s.goal_id, s.text, s.minutes, s.smaller_version) for s in suggestions] == [
        ("goal-move", "A 15-minute walk", 15, "Walk to the end of the street")
    ]
    assert mentor.suggest(owner, THURSDAY) == suggestions  # opening Today again
    mentor.pause_practice(owner, walk["id"], "pause")
    assert mentor.suggest(owner, "2026-10-23") == []
    with pytest.raises(DomainError):
        mentor.add_practice(owner, "goal-move", "Walk", 15, "", 0, "p2")


def test_a_paused_goal_produces_no_suggestions(mentor, owner):
    mentor.add_practice(owner, "goal-move", "A walk", 15, "A short walk", 3, "p1")
    mentor.add_practice(owner, "goal-calm", "Breathe for 5 minutes", 5, "Three breaths", 1, "p2")
    ports.register_personal_goals(
        lambda conn, ctx: [
            {"id": "goal-move", "state": "paused"},
            {"id": "goal-calm", "state": "active"},
        ]
    )
    try:
        assert [s.goal_id for s in mentor.suggest(owner, THURSDAY)] == ["goal-calm"]
    finally:
        ports.register_personal_goals(None)


def test_tiredness_shrinks_and_pain_rests_and_stop_stops(mentor, owner):
    mentor.add_practice(owner, "goal-move", "20 push-ups", 5, "5 push-ups", 1, "p1")
    first = mentor.suggest(owner, THURSDAY)[0]
    mentor.report(owner, "tired", None, "Slept badly", "s1")
    after = mentor.suggest(owner, THURSDAY)
    assert [(s.text, s.minutes) for s in after] == [("5 push-ups", 1)]
    assert after[0].id != first.id
    mentor.report(owner, "pain", None, "Shoulder hurts", "s2")
    rest = mentor.suggest(owner, THURSDAY)
    assert [(s.kind, s.minutes) for s in rest] == [("rest", 0)]
    assert mentor.suggest(owner, "2026-10-26") != rest  # pain fades after a day
    mentor.report(owner, "stop", "goal-move", None, "s3")
    assert mentor.suggest(owner, "2026-10-27") == []


def test_a_missed_day_brings_the_smaller_version_not_debt(mentor, owner):
    mentor.add_practice(owner, "goal-move", "A 20-minute run", 20, "A 5-minute jog", 5, "p1")
    yesterday = mentor.suggest(owner, "2026-10-21")[0]
    mentor.decide(owner, yesterday.id, "skip", "d1")
    today = mentor.suggest(owner, THURSDAY)
    assert [(s.text, s.minutes) for s in today] == [("A 5-minute jog", 5)]


def test_accepting_a_suggestion_is_the_only_way_it_becomes_an_action(mentor, owner):
    created = []

    def make_action(db, clock, ctx, suggestion, request_id):
        created.append((suggestion["id"], request_id))
        return "action-1"

    mentor.add_practice(owner, "goal-move", "A walk", 15, "A short walk", 3, "p1")
    suggestion = mentor.suggest(owner, THURSDAY)[0]
    assert created == []
    ports.register_accept_suggestion(make_action)
    try:
        accepted = mentor.decide(owner, suggestion.id, "accept", "a1")
        assert mentor.decide(owner, suggestion.id, "accept", "a1") == accepted
    finally:
        ports.register_accept_suggestion(None)
    assert accepted["state"] == "accepted" and accepted["action_id"] == "action-1"
    assert len(created) == 1


def test_reflections_are_personal_and_crisis_gets_care(mentor, owner):
    plain = mentor.reflect(owner, "The review went badly and I keep replaying it.", "r1")
    assert plain.personal is True and plain.care_response is None
    crisis = mentor.reflect(owner, "Honestly I don't want to be here anymore.", "r2")
    assert crisis.care_response == CARE_RESPONSE
    assert "14416" in CARE_RESPONSE and "112" in CARE_RESPONSE
    hinglish = mentor.reflect(owner, "kabhi kabhi lagta hai jeena nahi", "r3")
    assert hinglish.care_response == CARE_RESPONSE
    assert [r.id for r in mentor.reflections(owner)] == [hinglish.id, crisis.id, plain.id]


def test_personal_records_stay_out_of_learning_context(db, clock, mentor, owner):
    mentor.reflect(owner, "Frustrated with my manager today.", "r1")
    continuity = ContinuityService(db, clock)
    learning = continuity.context_inputs(owner, "workspace-a", "tutor")
    assert "reflections" not in learning
    assert "manager" not in str(learning)
    me = continuity.context_inputs(owner, None, "mentor")
    assert me["reflections"][0]["summary"] == "Frustrated with my manager today."
    MemoryService(db, clock).update_settings(owner, {"personal_in_learning": True}, "allow")
    assert "reflections" in continuity.context_inputs(owner, "workspace-a", "tutor")


def test_mentor_records_are_per_owner(mentor, owner, other_owner):
    mentor.add_practice(owner, "goal-move", "A walk", 15, "A short walk", 3, "p1")
    reflection = mentor.reflect(owner, "A hard day.", "r1")
    assert mentor.suggest(other_owner, THURSDAY) == []
    assert mentor.reflections(other_owner) == []
    suggestion = mentor.suggest(owner, THURSDAY)[0]
    with pytest.raises(DomainError) as err:
        mentor.decide(other_owner, suggestion.id, "skip", "x1")
    assert err.value.code == "not_found"
    assert reflection.id


def test_mentor_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        items = client.get("/api/v1/routine-items").json()["items"]
        assert {i["kind"] for i in items} == {"eye_break", "stretch", "lunch", "wind_down"}
        configured = client.post(
            "/api/v1/routine-items",
            json={
                "kind": "stretch",
                "enabled": True,
                "schedule": {"every_minutes": 90},
                "request_id": "c1",
            },
            headers=HEADERS,
        )
        assert configured.status_code == 200 and configured.json()["enabled"] is True
        assert client.get("/api/v1/routine-items/nudges?date=2026-10-22").status_code == 200
        reflection = client.post(
            "/api/v1/reflections",
            json={"message": "I want to die", "request_id": "r1"},
            headers=HEADERS,
        )
        assert reflection.status_code == 201
        assert reflection.json()["care_response"] == CARE_RESPONSE
        assert client.get("/api/v1/reflections").json()["items"][0]["id"] == reflection.json()["id"]


def test_suggestions_use_coaching_goals_end_to_end(tmp_path, fake_goals):
    from assistant import features

    ports.register_personal_goals(features._personal_goals)
    ports.register_accept_suggestion(features._accept_suggestion)
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Me", "request_id": "w1"}, headers=HEADERS
        ).json()
        ctx = app.state.services.identity.local_context()
        coaching = app.state.services.coaching
        goal = coaching.create_goal(ctx, workspace["id"], "Move more", True, "g1")
        learning_goal = coaching.create_goal(ctx, workspace["id"], "Learn Go", False, "g2")
        refused = client.post(
            "/api/v1/me/practices",
            json={
                "goal_id": learning_goal["id"],
                "title": "Read",
                "minutes": 10,
                "smaller_version": "One page",
                "smaller_minutes": 2,
                "request_id": "p0",
            },
            headers=HEADERS,
        )
        assert refused.status_code == 404  # only personal goals take practices
        practice = client.post(
            "/api/v1/me/practices",
            json={
                "goal_id": goal["id"],
                "title": "Walk",
                "minutes": 10,
                "smaller_version": "Stand up",
                "smaller_minutes": 1,
                "request_id": "p1",
            },
            headers=HEADERS,
        )
        assert practice.status_code == 201
        today = client.post(
            "/api/v1/me/suggestions",
            json={"local_date": THURSDAY, "request_id": "s1"},
            headers=HEADERS,
        ).json()["items"]
        assert [s["text"] for s in today] == ["Walk"]
        accepted = client.post(
            f"/api/v1/me/suggestions/{today[0]['id']}/accept",
            json={"request_id": "a1"},
            headers=HEADERS,
        ).json()
        action = coaching.get_action(ctx, accepted["action_id"])
        assert (action["title"], action["goal_id"]) == ("Walk", goal["id"])
        signal = client.post(
            "/api/v1/me/signals", json={"kind": "stop", "request_id": "st1"}, headers=HEADERS
        )
        assert signal.status_code == 201
        assert client.get("/api/v1/me/practices").json()["items"][0]["state"] == "paused"
