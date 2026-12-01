import pytest

from assistant.study_coach.teaching import (
    open_assignment,
    record_report,
    save_teacher_result,
    teacher_context,
    teacher_problems,
)
from assistant.study_coach.vault import empty_document

NOW = "2026-10-22T08:00:00+00:00"


@pytest.fixture
def document():
    document = empty_document()
    document["tracks"].append({
        "id": "t", "title": "HLD", "goal": "System design interviews", "status": "active",
        "revision": 1, "pace": "balanced", "tone": "warm", "outline": [], "notebook": "",
    })
    return document


def lesson(move="new", title="Sketch a URL shortener", minutes=30, **assignment):
    return {
        "move": move,
        "assignment": {
            "title": title,
            "what": "Draw the main components and the write path." if title else "",
            "finish_condition": "A diagram you can explain in two minutes." if title else "",
            "minutes": minutes if title else 0,
            "topic": "Caching",
            "carry_over_id": "",
            "resource_ids": [],
            "problem_ids": [],
            "set_aside_ids": [],
            **assignment,
        },
        "outline": {"add": [], "drop": [], "mark": []},
        "notebook": "",
        "letter": {"subject": "Today", "body": "A note."},
    }


def save(document, data, *, day="2026-10-22", occasion="morning", revision=1):
    return save_teacher_result(
        document, document["tracks"][0], data, revision=revision, slot=f"{day}:{occasion}",
        occasion=occasion, local_date=day, links=[], problems=[], now=NOW,
    )


def test_carry_over_reissues_the_same_assignment_without_stacking(document):
    save(document, lesson())
    first = open_assignment(document, "t")
    record_report(
        document, document["tracks"][0], outcome="not_done", reason="time", reason_text="",
        source="email", local_date="2026-10-22", now=NOW, assignment_id=first["id"],
    )

    assert save(document, lesson("carry_over", "", carry_over_id=first["id"]), day="2026-10-23")

    assert [item["id"] for item in document["assignments"]] == [first["id"]]
    assert open_assignment(document, "t")["issued"] == ["2026-10-22", "2026-10-23"]
    assert document["prepared"]["2026-10-23:morning"]["assignment_id"] == first["id"]


def test_reframe_sets_the_unfinished_piece_aside_and_it_returns_to_the_teacher(document):
    save(document, lesson())
    first = open_assignment(document, "t")

    save(
        document,
        lesson("step_back", "Revisit consistent hashing", set_aside_ids=[first["id"]]),
        day="2026-10-23",
    )

    second = open_assignment(document, "t")
    assert first["state"] == "set_aside" and second["title"] == "Revisit consistent hashing"
    context, inputs = teacher_context(
        document, document["tracks"][0], occasion="morning", local_date="2026-10-24",
        session_minutes=40, resources={}, practice={},
    )
    assert [item["id"] for item in context["set_aside"]] == [first["id"]]
    assert inputs["open_ids"] == [second["id"]]


def test_a_new_assignment_replaces_the_open_one(document):
    save(document, lesson())
    first = open_assignment(document, "t")

    save(document, lesson(title="Design a rate limiter"), day="2026-10-23")

    assert first["state"] == "replaced"
    assert [a["title"] for a in document["assignments"] if a["state"] == "assigned"] == [
        "Design a rate limiter"
    ]


def test_check_in_stops_daily_notes_until_a_conversation(document):
    assert save(document, lesson("check_in", ""))

    track = document["tracks"][0]
    assert track["status"] == "replan_needed" and track["revision"] == 2
    assert document["prepared"]["2026-10-22:morning"]["move"] == "check_in"
    assert open_assignment(document, "t") is None


def test_stale_revision_or_an_already_sent_slot_is_not_saved(document):
    assert not save(document, lesson(), revision=0)
    document["deliveries"].append(
        {"track_id": "t", "local_date": "2026-10-22", "kind": "morning", "state": "sent"}
    )
    assert not save(document, lesson())
    assert document["assignments"] == [] and document["prepared"] == {}


def test_outline_is_proposed_then_revised(document):
    data = lesson()
    data["outline"] = {"add": ["Caching", "Sharding", "Queues"], "drop": [], "mark": []}
    save(document, data)
    data = lesson(title="Shard a user table")
    data["outline"] = {
        "add": ["caching"], "drop": ["Queues"],
        "mark": [{"topic": "Caching", "status": "covered"}],
    }
    save(document, data, day="2026-10-23")

    assert document["tracks"][0]["outline"] == [
        {"topic": "Caching", "status": "covered"}, {"topic": "Sharding", "status": "planned"},
    ]


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        (lesson(resource_ids=["resource:made-up"]), "Use only supplied ids"),
        (lesson(minutes=90), "between 1 and 40"),
        (lesson(title=""), "needs an assignment"),
        (lesson("check_in"), "has no assignment"),
        ({**lesson(), "letter": {"subject": "Hi", "body": "See https://x.dev"}}, "URLs"),
        (lesson("carry_over", "", carry_over_id="nope"), "carry_over needs"),
    ],
)
def test_teacher_output_outside_the_contract_is_rejected(data, problem):
    inputs = {
        "resource_ids": ["resource:a"], "problem_ids": [], "assignment_ids": [],
        "open_ids": [], "session_minutes": 40, "needs_assignment": True, "allows_extra": False,
    }
    assert any(problem in item for item in teacher_problems(data, inputs))


def test_an_evening_note_issues_no_assignment():
    inputs = {
        "resource_ids": [], "problem_ids": [], "assignment_ids": [], "open_ids": [],
        "session_minutes": 40, "needs_assignment": False, "allows_extra": False,
    }
    assert teacher_problems(lesson("continue", ""), inputs) == []
    assert teacher_problems(lesson("continue"), inputs) == [
        "This note issues no new assignment; leave its fields empty."
    ]
    inputs["problem_ids"] = ["two-sum"]
    assert teacher_problems(lesson("continue", "", problem_ids=["two-sum"]), inputs)


def test_carry_over_must_fit_the_current_session(document):
    save(document, lesson(minutes=30))
    track = document["tracks"][0]
    current = open_assignment(document, track["id"])
    decision = lesson("carry_over", "", carry_over_id=current["id"])

    for limit in (10, 30):
        _, inputs = teacher_context(
            document, track, occasion="morning", local_date="2026-10-23",
            session_minutes=limit, resources={}, practice={},
        )
        assert bool(teacher_problems(decision, inputs)) == (limit == 10)

    _, inputs = teacher_context(
        document, track, occasion="morning", local_date="2026-10-23",
        session_minutes=10, resources={}, practice={},
    )
    assert teacher_problems(lesson("continue", ""), inputs) == []
    assert save(document, lesson("continue", ""), day="2026-10-23")
    assert track["status"] == "active" and current["issued"] == ["2026-10-22"]
