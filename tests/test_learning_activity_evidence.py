"""Assistance is recorded evidence, not a claim the model or client can make."""

from datetime import timedelta

import pytest

from assistant.core.contracts import DomainError
from assistant.learning.activities import ActivityService
from assistant.learning.evidence import LearningEvidence
from assistant.maps.service import MapService


@pytest.fixture
def topic(db, clock, owner):
    proposed = MapService(db, clock).adopt_seed(owner, "workspace-a", "dsa", "map")
    return proposed["nodes"][0]["id"]


@pytest.fixture
def activities(db, clock):
    return ActivityService(db, clock)


def spec(topic=None, variant="first"):
    return {
        "version": 1,
        "kind": "choose",
        "topic_id": topic,
        "prompt": "Which queue processes the oldest item first?",
        "choices": [{"id": "a", "text": "FIFO"}, {"id": "b", "text": "LIFO"}],
        "solution": "a",
        "rubric": "FIFO processes arrivals in arrival order.",
        "hints": ["Think about the first arrival."],
        "source_refs": [],
        "task_family": "queues",
        "variant_id": variant,
        "reviewed": True,
    }


def act(service, owner, run, action, request):
    return service.act(owner, run["id"], action, run["revision"], request)


def test_hint_and_solution_exposure_never_count_as_independent(activities, db, clock, owner, topic):
    run = activities.create(owner, "workspace-a", spec(topic), "create")
    assert "solution" not in run and "rubric" not in run
    hinted = act(activities, owner, run, {"type": "hint"}, "hint")
    answered = act(activities, owner, hinted, {"type": "submit", "value": "a"}, "answer")
    evidence = LearningEvidence(db, clock).summary(owner, topic)
    assert answered["feedback"]["outcome"] == "right"
    assert evidence["with_help"] == 1 and evidence["independent_in_session"] == 0


def test_reveal_then_new_run_next_day_keeps_exposure(activities, db, clock, owner, topic):
    first = activities.create(owner, "workspace-a", spec(topic), "first")
    act(activities, owner, first, {"type": "reveal"}, "reveal")
    clock.advance(days=2)
    second = activities.create(owner, "workspace-a", spec(topic), "second")
    act(activities, owner, second, {"type": "submit", "value": "a"}, "answer")
    result = LearningEvidence(db, clock).summary(owner, topic)
    assert result["with_help"] == 1 and result["independent_in_session"] == 0


def test_retry_has_one_attempt(activities, db, owner, topic):
    run = activities.create(owner, "workspace-a", spec(topic), "create")
    action = {"type": "submit", "value": "a"}
    result = act(activities, owner, run, action, "answer")
    assert act(activities, owner, run, action, "answer") == result
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 1
    with pytest.raises(DomainError):
        act(activities, owner, run, {"type": "submit", "value": "b"}, "answer")


def test_two_owners_cannot_attach_each_others_topics(activities, owner, other_owner, topic):
    with pytest.raises(DomainError):
        activities.create(other_owner, "workspace-b", spec(topic), "bad")
    run = activities.create(owner, "workspace-a", spec(topic), "create")
    with pytest.raises(DomainError):
        activities.get(other_owner, run["id"])


def test_disputed_review_does_not_promote(activities, db, clock, owner, topic):
    from assistant.learning.service import LearningService

    run = activities.create(owner, "workspace-a", spec(topic), "create")
    answered = act(activities, owner, run, {"type": "submit", "value": "a"}, "answer")
    evidence = LearningEvidence(db, clock)
    assert evidence.summary(owner, topic)["independent_in_session"] == 1
    LearningService(db, clock).dispute(
        owner, "attempt_feedback", answered["feedback"]["id"], "Ambiguous question", "dispute"
    )
    result = evidence.summary(owner, topic)
    assert result["independent_in_session"] == 0 and result["disputed"] == 1


def test_delayed_requires_separate_attempt_after_24_hours(activities, db, clock, owner, topic):
    first = activities.create(owner, "workspace-a", spec(topic), "first")
    act(activities, owner, first, {"type": "submit", "value": "a"}, "one")
    evidence = LearningEvidence(db, clock)
    assert evidence.summary(owner, topic)["delayed"] == 0
    clock.advance(seconds=timedelta(hours=25).total_seconds())
    second_spec = spec(topic, "second")
    second_spec["prompt"] = "Which queue serves arrivals in order?"
    second = activities.create(owner, "workspace-a", second_spec, "second")
    act(activities, owner, second, {"type": "submit", "value": "a"}, "two")
    result = evidence.summary(owner, topic)
    assert result["delayed"] == 1 and result["different_task"] == 1


def test_invalid_or_stale_action_cannot_overwrite(activities, owner, topic):
    run = activities.create(owner, "workspace-a", spec(topic), "create")
    act(activities, owner, run, {"type": "hint"}, "hint")
    with pytest.raises(DomainError):
        act(activities, owner, run, {"type": "submit", "value": "a"}, "stale")
