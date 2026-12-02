import pytest

from assistant.study_coach.teaching import (
    apply_assignment_draft,
    open_assignment,
    record_report,
    save_teacher_result,
    teacher_context,
    teacher_problems,
    track_status_history,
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


def save(document, data, *, day="2026-10-22", occasion="morning", revision=1, sent=True):
    saved = save_teacher_result(
        document, document["tracks"][0], data, revision=revision, slot=f"{day}:{occasion}",
        occasion=occasion, local_date=day, links=[], problems=[], now=NOW,
    )
    prepared = document["prepared"].get(f"{day}:{occasion}") or {}
    if saved and sent and prepared.get("assignment_draft"):
        delivery = {
            "id": f"{day}-{occasion}", "key": f"{day}:email:{occasion}", "track_id": "t",
            "local_date": day, "kind": occasion, "channel": "email", "state": "sent",
            "track_revision": prepared["revision"], "assignment_id": None,
            "assignment_draft": dict(prepared["assignment_draft"]), "body": "",
            "created_at": NOW,
        }
        apply_assignment_draft(document, delivery, NOW)
        document["deliveries"].append(delivery)
    return saved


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
    assert document["deliveries"][-1]["assignment_id"] == first["id"]


def test_morning_work_is_recorded_only_once_the_note_is_sent(document):
    save(document, lesson())
    first = open_assignment(document, "t")

    assert save(document, lesson(title="Design a rate limiter"), day="2026-10-23", sent=False)

    assert open_assignment(document, "t") is first and first["state"] == "assigned"
    assert [item["title"] for item in document["assignments"]] == ["Sketch a URL shortener"]
    delivery = {
        "id": "late", "track_id": "t", "local_date": "2026-10-23", "kind": "morning",
        "track_revision": 1,
        "assignment_draft": document["prepared"]["2026-10-23:morning"]["assignment_draft"],
    }
    apply_assignment_draft(document, delivery, NOW)
    assert first["state"] == "replaced"
    assert open_assignment(document, "t")["id"] == delivery["assignment_id"]
    assert "assignment_draft" not in delivery


def test_requested_note_gets_all_retained_correspondence_from_both_days(document):
    days = ["2026-10-20", "2026-10-21", "2026-10-22"]
    for day in days:
        for index in range(14):
            document["discussion"].append({
                "role": "user", "track_id": "t", "source": "email" if index % 2 else "telegram",
                "text": f"Reply {index} on {day}", "created_at": f"{day}T10:{index:02d}:00+00:00",
            })
        for index in range(8):
            document["deliveries"].append({
                "id": f"{day}-{index}", "key": f"{day}:{index}", "track_id": "t",
                "channel": "email", "state": "sent", "local_date": day,
                "kind": "on_demand" if index < 7 else "morning",
                "subject": f"Subject {index}", "body": f"Note {index} on {day}",
                "created_at": f"{day}T09:{index:02d}:00+00:00",
            })

    context, _ = teacher_context(
        document, document["tracks"][0], occasion="requested", local_date=days[-1],
        session_minutes=30, resources={}, practice={},
    )

    timeline = context["recent_discussion"]
    recent = days[1:]
    assert sorted(item["text"] for item in timeline) == sorted(
        [item["text"] for item in document["discussion"] if item["created_at"][:10] in recent]
        + [item["body"] for item in document["deliveries"] if item["local_date"] in recent]
    )
    assert [item["at"] for item in timeline] == sorted(item["at"] for item in timeline)
    assert {item["role"] for item in timeline if item["text"].startswith("Note")} == {"assistant"}
    assert {item["role"] for item in timeline if item["text"].startswith("Reply")} == {"user"}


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
        (lesson("check_in"), "Leave assignment empty"),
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
    assert "This note issues no new assignment; leave its fields empty." in teacher_problems(
        lesson("continue"), inputs,
    )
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


def test_history_recovers_legacy_study_records_from_the_selected_track(document):
    document["milestones"] = [
        {"id": "m", "track_id": "t", "title": "Trace a cache miss", "state": "reported_complete"},
        {
            "id": "other", "track_id": "another-track", "title": "Unrelated private work",
            "state": "reported_complete",
        },
    ]
    document["checkins"] = [
        {"track_id": "t", "local_date": "2026-10-21", "milestone_id": "m", "state": "completed"},
        {
            "track_id": "another-track", "local_date": "2026-10-22",
            "milestone_id": "other", "state": "completed",
        },
    ]
    document["receipts"] = [
        {"id": "track.update:old-pause", "result": {
            "id": "t", "status": "paused", "updated_at": "2026-10-20T08:00:00+00:00",
        }},
        {"id": "direction.resume:old-resume", "result": {
            "id": "t", "status": "active", "updated_at": "2026-10-21T08:00:00+00:00",
        }},
    ]
    context, _ = teacher_context(
        document, document["tracks"][0], occasion="requested", local_date="2026-10-23",
        session_minutes=30, resources={}, practice={},
        schedule_changes=track_status_history(document, document["tracks"][0]),
    )
    history = context["study_history"]
    assert [item["title"] for item in history["completed"]] == ["Trace a cache miss"]
    assert [event["status"] for event in history["schedule"]["changes"]] == ["paused", "active"]
    assert "Unrelated private work" not in str(history)
