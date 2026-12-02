from datetime import timedelta

import pytest

from assistant.core.contracts import DomainError
from assistant.jobs.service import JobService
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.vault import EncryptedStudyVault


class MemoryKeys:
    def __init__(self):
        self.values = {}

    def get(self, owner_id):
        return self.values.get(owner_id)

    def set(self, owner_id, key):
        self.values[owner_id] = key

    def delete(self, owner_id):
        self.values.pop(owner_id, None)


def service(db, clock):
    return StudyCoachService(db, clock, EncryptedStudyVault(db, MemoryKeys(), clock.now))


def initialized(coach, owner):
    setup = coach.setup(owner)
    coach.confirm_recovery(owner, setup["recovery_key"])


def test_capture_stays_encrypted_and_retries_do_not_duplicate(db, clock, owner):
    coach = service(db, clock)
    initialized(coach, owner)
    track = coach.create_track(
        owner,
        {
            "title": "30-day systems prep",
            "goal": "Prepare for a systems design interview",
            "target_date": "2026-11-21",
            "weekly_minutes": 300,
            "subscription_ids": [],
        },
        "track-1",
    )
    private_text = "Private lesson outline and goals"
    captured = coach.capture_source(
        owner,
        track["id"],
        url="https://hello.example/course/week-1?access_token=secret#lesson",
        title="Week one",
        text=private_text,
        selection=False,
        request_id="capture-1",
    )
    retried = coach.capture_source(
        owner,
        track["id"],
        url="https://hello.example/course/week-1?access_token=secret#lesson",
        title="Week one",
        text=private_text,
        selection=False,
        request_id="capture-1",
    )

    assert retried == captured
    assert captured["url"] == "https://hello.example/course/week-1"
    assert coach.source(owner, track["id"], captured["id"])["text"] == private_text
    assert "text" not in coach.data(owner)["sources"][0]
    with db.read() as conn:
        stored = conn.execute(
            "SELECT ciphertext FROM study_vaults WHERE owner_id = ?",
            (owner.owner_id,),
        ).fetchone()["ciphertext"]
        source_count = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        chunk_count = conn.execute("SELECT COUNT(*) FROM source_chunks").fetchone()[0]
    assert private_text not in stored
    assert source_count == 0
    assert chunk_count == 0


def test_daily_selection_shows_only_reviewed_course_work_and_respects_availability(
    db, clock, owner
):
    coach = service(db, clock)
    initialized(coach, owner)
    track = coach.create_track(
        owner,
        {
            "title": "System design",
            "goal": "Be ready to explain a design",
            "target_date": "2026-11-21",
            "weekly_minutes": 350,
            "subscription_ids": [],
        },
        "track-1",
    )
    source = coach.capture_source(
        owner,
        track["id"],
        url="https://hello.example/plan",
        title="Plan",
        text="First, study caching and estimate a daily active user load.",
        selection=False,
        request_id="capture-1",
    )
    proposal = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Study caching",
            "finish_condition": "Explain a cache invalidation strategy",
            "smaller_version": "Name one invalidation trade-off",
            "minutes": 60,
            "target_date": "2026-10-25",
            "source_id": source["id"],
            "quote": "study caching",
        },
        "proposal-1",
    )
    assert proposal["state"] == "proposed"

    coach.settings(
        owner,
        {"availability": {"thu": 25}, "enabled": True, "channels": {"telegram": True}},
    )
    assert coach.today(owner)["milestone"] is None

    accepted = coach.review_milestone(
        owner,
        proposal["id"],
        {"state": "accepted"},
        "review-1",
    )
    assert accepted["state"] == "accepted"
    today = coach.today(owner)
    assert today["track"]["id"] == track["id"]
    assert today["milestone"]["suggested_minutes"] == 25
    assert today["milestone"]["suggested_smaller_version"] == "Name one invalidation trade-off"


def test_self_report_does_not_change_learning_evidence_or_other_owner_data(
    db, clock, owner, other_owner
):
    coach = service(db, clock)
    initialized(coach, owner)
    track = coach.create_track(owner, {"title": "DSA prep", "goal": "Practice graphs"}, "track-1")

    report = coach.record_report(
        owner, track_id=track["id"], outcome="done", reason="none", reason_text="",
        source="app", local_date="2026-10-22", request_id="report-1",
    )

    assert report["state"] == "completed" and report["outcome"] == "done"
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 0
    with pytest.raises(DomainError, match="Set up the study vault"):
        coach.data(other_owner)


def sent_note(coach, owner, clock, track, **fields):
    now = clock.now()
    coach.claim_delivery(
        owner,
        {
            "id": "delivery",
            "key": "key",
            "state": "dispatching",
            "kind": "morning",
            "channel": "email",
            "recipient": "self@example.com",
            "track_id": track["id"],
            "track_revision": track["revision"],
            "milestone": None,
            "local_date": "2026-10-22",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            **fields,
        },
        now.isoformat(),
    )
    coach.finish_delivery(owner, "delivery", "sent", provider_ref="provider")


def reading(outcome="none", reason="none", reason_text="", requests=()):
    return {
        "outcome": outcome, "reason": reason, "reason_text": reason_text,
        "requests": [request(**item) for item in requests],
        "wants_conversation": False, "summary": "",
    }


def request(kind, explicit=True, **values):
    return {
        "kind": kind, "detail": values.pop("detail", ""), "explicit": explicit, "goal": "",
        "title": "", "date": "", "pace": "", "tone": "", "minutes": 0, "weekday": "", **values,
    }


@pytest.fixture
def emailed(db, clock, owner):
    coach = StudyCoachService(
        db, clock, EncryptedStudyVault(db, MemoryKeys(), clock.now), jobs=JobService(db, clock)
    )
    initialized(coach, owner)
    subscription = coach.create_subscription(
        owner, {"provider": "Academy", "name": "LLD course", "subject": "LLD"}, "sub"
    )
    track = coach.create_track(
        owner,
        {"title": "LLD", "goal": "Practice class design", "subscription_ids": [subscription["id"]]},
        "track",
    )
    coach.settings(
        owner, {"enabled": True, "channels": {"email": True}, "availability": {"thu": 40}}
    )
    coach.set_verified_email(owner, "self@example.com")
    sent_note(coach, owner, clock, track)
    return coach, track


def test_reply_waits_unread_until_the_model_reads_it_and_applies_once(db, clock, owner, emailed):
    coach, track = emailed

    for _ in range(2):
        assert coach.add_pending_reply(
            owner, delivery_id="delivery", message_id="reply", text="Too much. Deadline 12 Dec."
        )
    document = coach.data(owner)
    assert [item["id"] for item in document["pending_replies"]] == ["reply"]
    assert document["checkins"] == []
    with db.read() as conn:
        payloads = [row[0] for row in conn.execute("SELECT payload_json FROM jobs")]
    assert payloads and all("Too much" not in payload for payload in payloads)

    result = reading(
        "not_done", "too_much", "It felt like a lot",
        [
            {"kind": "deadline", "date": "2026-12-12"},
            {"kind": "workload", "explicit": False, "detail": "wants it lighter"},
        ],
    )
    for _ in range(2):
        coach.apply_reply_reading(owner, "reply", result)

    document = coach.data(owner)
    updated = coach.track(owner, track["id"])
    assert document["pending_replies"] == []
    assert [item["state"] for item in document["checkins"]] == ["too_much"]
    assert updated["target_date"] == "2026-12-12"
    assert updated["inbox"][-1]["requests"] == [
        {"kind": "workload", "detail": "wants it lighter"}
    ]
    assert [item["text"] for item in coach.discussion(owner)] == ["Too much. Deadline 12 Dec."]


def test_only_explicit_typed_changes_apply_and_goal_keeps_subscriptions(
    db, clock, owner, emailed
):
    coach, track = emailed
    coach.add_pending_reply(owner, delivery_id="delivery", message_id="m1", text="musing")
    coach.apply_reply_reading(owner, "m1", reading(requests=[
        {"kind": "goal", "explicit": False, "goal": "a bit less this week", "title": "less"},
    ]))
    assert coach.track(owner, track["id"])["goal"] == "Practice class design"

    coach.add_pending_reply(owner, delivery_id="delivery", message_id="m2", text="switch")
    coach.apply_reply_reading(owner, "m2", reading(requests=[
        {"kind": "goal", "goal": "Design parking-lot systems", "title": "LLD systems"},
        {"kind": "time_cap", "date": "2026-10-29", "minutes": 15},
    ]))

    updated = coach.track(owner, track["id"])
    assert (updated["title"], updated["goal"]) == ("LLD systems", "Design parking-lot systems")
    assert updated["subscription_ids"] == track["subscription_ids"]
    assert coach.today(owner, clock.now() + timedelta(days=7))["session_minutes"] == 15
    coach.apply_changes(owner, track["id"], [request("tone", tone="direct")], "different-tone")
    assert coach.today(owner, clock.now() + timedelta(days=7))["session_minutes"] == 15
    assert coach.today(owner, clock.now() + timedelta(days=14))["session_minutes"] == 40


def test_source_reference_must_be_owned_by_the_same_track_and_quote_its_text(db, clock, owner):
    coach = service(db, clock)
    initialized(coach, owner)
    track = coach.create_track(
        owner,
        {
            "title": "Track",
            "goal": "Study",
            "target_date": "2026-11-21",
            "subscription_ids": [],
        },
        "track-1",
    )
    source = coach.capture_source(
        owner,
        track["id"],
        url="https://hello.example/plan",
        title="Plan",
        text="Review queues and retry behavior.",
        selection=False,
        request_id="capture-1",
    )

    with pytest.raises(DomainError, match="quote text"):
        coach.propose_milestone(
            owner,
            track["id"],
            {
                "title": "Make a queue",
                "finish_condition": "Explain it",
                "minutes": 30,
                "source_id": source["id"],
                "quote": "Build an unrelated service",
            },
            "proposal-1",
        )
    assert coach.data(owner)["milestones"] == []


def test_extraction_jobs_exclude_source_text_and_reject_bad_quotes_and_stale_tracks(
    db, clock, owner
):
    coach = StudyCoachService(
        db,
        clock,
        EncryptedStudyVault(db, MemoryKeys(), clock.now),
        jobs=JobService(db, clock),
    )
    initialized(coach, owner)
    track = coach.create_track(
        owner,
        {
            "title": "Track",
            "goal": "Study",
            "target_date": "2026-11-21",
            "subscription_ids": [],
        },
        "track-1",
    )
    private_text = "Study queue backpressure and retry behavior."
    source = coach.capture_source(
        owner,
        track["id"],
        url="https://hello.example/plan",
        title="Plan",
        text=private_text,
        selection=False,
        request_id="capture-1",
    )

    job = coach.queue_milestone_extraction(owner, track["id"], source["id"], "extract-1")
    assert private_text not in str(job.payload)
    assert job.payload == {
        "track_id": track["id"],
        "source_id": source["id"],
        "track_revision": 1,
    }

    proposal = {
        "title": "Study queues",
        "finish_condition": "Explain backpressure",
        "minutes": 30,
        "quote": "Invented page quote",
    }
    with pytest.raises(DomainError, match="quote is not in the captured page"):
        coach.save_extracted_milestones(
            owner, track["id"], source["id"], 1, [proposal], "bad-quote"
        )
    assert coach.data(owner)["milestones"] == []

    coach.update_track(owner, track["id"], {"goal": "Study queue design"}, "track-update")
    proposal["quote"] = "queue backpressure"
    with pytest.raises(DomainError, match="track changed"):
        coach.save_extracted_milestones(
            owner, track["id"], source["id"], 1, [proposal], "stale-extraction"
        )
    assert coach.data(owner)["milestones"] == []


def test_deleting_a_capture_stales_its_proposal_and_allows_dismissal(db, clock, owner):
    coach = service(db, clock)
    initialized(coach, owner)
    track = coach.create_track(
        owner,
        {
            "title": "Track",
            "goal": "Study",
            "target_date": "2026-11-21",
            "subscription_ids": [],
        },
        "track-1",
    )
    source = coach.capture_source(
        owner,
        track["id"],
        url="https://hello.example/plan",
        title="Plan",
        text="Study cache invalidation.",
        selection=False,
        request_id="capture-1",
    )
    proposal = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Study caching",
            "finish_condition": "Explain cache invalidation",
            "minutes": 30,
            "source_id": source["id"],
            "quote": "Study cache invalidation",
        },
        "proposal-1",
    )
    coach.delete_source(owner, track["id"], source["id"], "source-delete-1")

    stale = coach.data(owner)["milestones"][0]
    assert stale["state"] == "stale" and stale["source_id"] is None
    dismissed = coach.review_milestone(
        owner, proposal["id"], {"state": "dismissed"}, "dismiss-stale-1"
    )
    assert dismissed["state"] == "dismissed"


def test_settings_and_deletion_keep_the_encrypted_document_intact(db, clock, owner):
    coach = service(db, clock)
    initialized(coach, owner)
    subscription = coach.create_subscription(
        owner,
        {
            "name": "Interview course",
            "provider": "Example Academy",
            "subject": "System design",
            "expires_on": None,
            "url": "https://academy.example/course",
            "notes": None,
        },
        "subscription-1",
    )
    track = coach.create_track(
        owner,
        {
            "title": "30-day systems prep",
            "goal": "Prepare for a systems design interview",
            "target_date": "2026-11-21",
            "weekly_minutes": 300,
            "subscription_ids": [subscription["id"]],
        },
        "track-1",
    )
    coach.settings(
        owner,
        {
            "enabled": True,
            "availability": {"thu": 30},
            "channels": {"telegram": True, "email": False},
        },
    )
    assert coach.data(owner)["tracks"][0]["id"] == track["id"]
    assert coach.settings(owner)["availability"]["thu"] == 30

    deleted = coach.delete_track(owner, track["id"], "delete-track-1")
    assert deleted == {"deleted": track["id"]}
    assert coach.delete_track(owner, track["id"], "delete-track-1") == deleted
    assert coach.data(owner)["tracks"] == []
    assert coach.data(owner)["settings"]["enabled"] is True
    assert coach.delete_subscription(owner, subscription["id"], "delete-subscription-1") == {
        "deleted": subscription["id"]
    }
    assert coach.data(owner)["subscriptions"] == []


def test_a_check_in_today_does_not_raise_todays_sustainable_budget(db, clock, owner):
    coach = service(db, clock)
    initialized(coach, owner)
    track = coach.create_track(owner, {"title": "DSA prep", "goal": "Practice graphs"}, "track-1")
    coach.apply_changes(owner, track["id"], [
        {"kind": "pace", "pace": "sustainable", "explicit": True},
    ], "pace")
    coach.settings(owner, {"availability": {"thu": 60}})
    today = coach.today(owner)["local_date"]
    for day in ("2026-10-20", "2026-10-21", today):
        coach.record_report(
            owner, track_id=track["id"], outcome="done", reason="none", reason_text="",
            source="app", local_date=day, request_id=f"done-{day}",
        )

    assert coach.today(owner)["session_minutes"] == 12
