import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.continuity.profile import INITIAL_REVISION, ProfileProposal, ProfileService
from assistant.core.contracts import DomainError
from assistant.workspaces.service import SettingsService

HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def profiles(db, clock):
    return ProfileService(db, clock)


def test_a_new_profile_is_empty_with_the_settings_style(profiles, owner):
    profile = profiles.get(owner)
    assert profile.revision == INITIAL_REVISION
    assert profile.goals == [] and profile.work_hours == {}
    assert (profile.directness, profile.language) == ("direct", "english")
    assert profiles.view(owner)["profile"]["onboarded_at"] is None


def test_an_edit_needs_the_expected_revision(profiles, owner):
    changes = {
        "work_hours": {"mon": {"start": "09:30", "end": "18:30"}, "sat": None},
        "routine": {"wake": "06:45", "lunch": "13:00-13:45", "night": "read before bed"},
        "weekly_availability": {"mon": 45, "sun": 120},
        "goals": ["Get confident with Java concurrency"],
    }
    saved = profiles.update(owner, changes, INITIAL_REVISION, "u1")["profile"]
    assert saved["revision"] != INITIAL_REVISION
    assert saved["routine"]["lunch"] == "13:00-13:45"
    with pytest.raises(DomainError) as err:
        profiles.update(owner, {"goals": []}, INITIAL_REVISION, "u2")
    assert err.value.code == "stale_revision"
    assert err.value.details["current_revision"] == saved["revision"]
    assert profiles.update(owner, changes, INITIAL_REVISION, "u1")["profile"] == saved


def test_invalid_profile_values_are_rejected(profiles, owner):
    for bad in (
        {"work_hours": {"funday": {"start": "09:00", "end": "17:00"}}},
        {"work_hours": {"mon": {"start": "18:00", "end": "09:00"}}},
        {"routine": {"brunch": "11:00"}},
        {"weekly_availability": {"mon": -5}},
        {"directness": "rude"},
        {"favourite_colour": "blue"},
    ):
        with pytest.raises(DomainError) as err:
            profiles.update(owner, bad, INITIAL_REVISION, f"bad-{len(str(bad))}")
        assert err.value.code == "invalid"


def test_style_changes_go_through_settings(db, clock, profiles, owner):
    profiles.update(owner, {"directness": "blunt", "language": "hinglish"}, INITIAL_REVISION, "u1")
    settings = SettingsService(db, clock).get(owner)
    assert (settings["directness"], settings["language"]) == ("blunt", "hinglish")
    SettingsService(db, clock).update(owner, {"directness": "gentle"}, "s1")
    assert profiles.get(owner).directness == "gentle"


def test_an_inferred_fact_waits_as_a_proposal(profiles, owner):
    proposal = profiles.propose(
        owner,
        ProfileProposal(
            field="motivators",
            value="Seeing a working demo",
            reason="Said so after finishing the queue exercise.",
            origin_message_id="m-1",
        ),
        "p1",
    )
    assert profiles.get(owner).motivators == []
    view = profiles.view(owner)
    assert [p["id"] for p in view["proposals"]] == [proposal["id"]]
    accepted = profiles.accept(owner, proposal["id"], INITIAL_REVISION, "a1")
    assert accepted["profile"]["motivators"] == ["Seeing a working demo"]
    assert accepted["proposals"] == []


def test_the_owner_can_correct_or_dismiss_a_proposal(profiles, owner):
    first = profiles.propose(
        owner, ProfileProposal("work_location", {"mon": "office"}, "Mentioned Monday.", None), "p1"
    )
    second = profiles.propose(
        owner, ProfileProposal("avoid_topics", "football", "Seemed bored.", None), "p2"
    )
    view = profiles.accept(owner, first["id"], INITIAL_REVISION, "a1", value={"mon": "home"})
    assert view["profile"]["work_location"] == {"mon": "home"}
    view = profiles.dismiss(owner, second["id"], "d1")
    assert view["profile"]["avoid_topics"] == []
    assert view["proposals"] == []
    with pytest.raises(DomainError) as err:
        profiles.accept(owner, second["id"], view["profile"]["revision"], "a2")
    assert err.value.code == "conflict"
    with pytest.raises(DomainError) as err:
        profiles.propose(owner, ProfileProposal("work_hours", {"mon": "all day"}, "x", None), "p3")
    assert err.value.code == "invalid"


def test_profiles_are_per_owner(profiles, owner, other_owner):
    profiles.update(owner, {"goals": ["Run 5k"]}, INITIAL_REVISION, "u1")
    assert profiles.get(other_owner).goals == []
    proposal = profiles.propose(owner, ProfileProposal("goals", "Sleep by 23:00", "r", None), "p1")
    with pytest.raises(DomainError) as err:
        profiles.accept(other_owner, proposal["id"], INITIAL_REVISION, "x1")
    assert err.value.code == "not_found"


def test_profile_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        first = client.get("/api/v1/profile").json()
        assert first["profile"]["revision"] == INITIAL_REVISION
        assert first["proposals"] == []
        saved = client.put(
            "/api/v1/profile",
            json={
                "changes": {"goals": ["Ship the assistant"]},
                "expected_revision": INITIAL_REVISION,
                "complete_onboarding": True,
                "request_id": "u1",
            },
            headers=HEADERS,
        )
        assert saved.status_code == 200
        assert saved.json()["profile"]["onboarded_at"] is not None
        stale = client.put(
            "/api/v1/profile",
            json={"changes": {}, "expected_revision": INITIAL_REVISION, "request_id": "u2"},
            headers=HEADERS,
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "stale_revision"
