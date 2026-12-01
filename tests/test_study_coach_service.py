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


def test_daily_selection_uses_candidates_without_approval_and_respects_availability(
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
    assert coach.today(owner)["milestone"]["id"] == proposal["id"]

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
    track = coach.create_track(
        owner,
        {
            "title": "DSA prep",
            "goal": "Practice graphs",
            "target_date": "2026-11-21",
            "weekly_minutes": 200,
            "subscription_ids": [],
        },
        "track-1",
    )
    proposal = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Review BFS",
            "finish_condition": "Trace BFS on one graph",
            "minutes": 30,
        },
        "proposal-1",
    )
    coach.review_milestone(owner, proposal["id"], {"state": "accepted"}, "review-1")
    report = coach.checkin(
        owner,
        {
            "local_date": "2026-10-22",
            "track_id": track["id"],
            "milestone_id": proposal["id"],
            "state": "completed",
        },
        "checkin-1",
    )

    assert report["state"] == "completed"
    assert coach.data(owner)["milestones"][0]["state"] == "reported_complete"
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 0
    with pytest.raises(DomainError, match="Set up the study vault"):
        coach.data(other_owner)


@pytest.mark.parametrize(
    ("text", "report_count", "next_minutes"),
    [
        ("It was too much. Move my deadline to 2026-12-12.", 1, 20),
        ("Less tomorrow. Move my deadline to 2026-12-12.", 0, 15),
    ],
)
def test_verified_reply_adjusts_next_work_and_explicit_deadline_once(
    db, clock, owner, text, report_count, next_minutes
):
    coach = service(db, clock)
    initialized(coach, owner)
    track = coach.create_track(owner, {"title": "LLD", "goal": "Practice class design"}, "track")
    coach.settings(
        owner,
        {
            "enabled": True,
            "channels": {"email": True},
            "availability": {"thu": 40, "fri": 40},
        },
    )
    coach.set_verified_email(owner, "self@example.com")
    step = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Practice class design",
            "minutes": 30,
            "finish_condition": "Draw a class diagram",
            "smaller_version": "Draw two related classes",
        },
        "step",
    )
    now = clock.now()
    delivery = {
        "id": "delivery",
        "key": "key",
        "state": "dispatching",
        "kind": "morning",
        "channel": "email",
        "recipient": "self@example.com",
        "track_id": track["id"],
        "track_revision": 1,
        "milestone": step,
        "local_date": "2026-10-22",
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    coach.claim_delivery(owner, delivery, now.isoformat())
    coach.finish_delivery(owner, "delivery", "sent", provider_ref="provider")
    for _ in range(2):
        coach.receive_study_reply(
            owner,
            delivery_id="delivery",
            message_id="reply",
            text=text,
        )

    assert coach.track(owner, track["id"])["target_date"] == "2026-12-12"
    assert len(coach.data(owner)["checkins"]) == report_count
    tomorrow = coach.today(owner, now + timedelta(days=1))["milestone"]
    assert tomorrow["suggested_minutes"] == next_minutes
    assert tomorrow["finish_condition"] == "Draw two related classes"


@pytest.mark.parametrize(
    ("reply", "next_minutes", "needs_discussion", "change_direction", "read_days_later", "state"),
    [
        ("Less tomorrow", 20, False, False, 0, None),
        ("I only have 15 minutes tomorrow.", 15, False, False, 0, None),
        (
            "Could we keep tomorrow to 15 minutes? Or maybe leave it at 30?",
            40,
            True,
            False,
            0,
            None,
        ),
        ("Keep the next session to 15 minutes, please.", 40, True, True, 0, None),
        ("I only have 15 minutes tomorrow.", 15, False, False, 2, None),
        ("I only have 15 minutes tomorrow.", 40, True, False, 3, None),
        ("Partly done. Keep tomorrow to 15 or 30 minutes?", 40, True, False, 0, "partial"),
        ("Done. Less tomorrow.", 10, False, False, 0, "completed"),
    ],
)
def test_email_workload_request_applies_to_one_scheduled_session(
    db,
    clock,
    owner,
    reply,
    next_minutes,
    needs_discussion,
    change_direction,
    read_days_later,
    state,
):
    coach = service(db, clock)
    initialized(coach, owner)
    track = coach.create_track(owner, {"title": "Queues", "goal": "Practice queues"}, "track")
    coach.settings(
        owner,
        {
            "enabled": True,
            "channels": {"email": True},
            "availability": {"thu": 40, "sat": 40, "sun": 40},
        },
    )
    coach.set_verified_email(owner, "self@example.com")
    step = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Practice queues",
            "minutes": 40,
            "finish_condition": "Trace two messages",
        },
        "step",
    )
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
            "milestone": step,
            "local_date": "2026-10-22",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        },
        now.isoformat(),
    )
    coach.finish_delivery(owner, "delivery", "sent", provider_ref="provider")

    if change_direction:
        coach.update_track(owner, track["id"], {"tone": "direct"}, "update-track")
    clock.advance(days=read_days_later)
    coach.receive_study_reply(
        owner, delivery_id="delivery", message_id="reply", text=reply, sent_at=now
    )

    reports = coach.data(owner)["checkins"]
    assert [report["state"] for report in reports] == ([state] if state else [])
    discussion = coach.discussion(owner)
    assert [item["role"] for item in discussion] == (["user"] if needs_discussion else [])
    assert coach.today(owner, now + timedelta(days=1))["milestone"] is None
    next_session = coach.today(owner, now + timedelta(days=2))
    assert next_session["milestone"]["suggested_minutes"] == next_minutes
    later_session = coach.today(owner, now + timedelta(days=3))
    normal_minutes = 20 if state == "completed" else 40
    assert later_session["milestone"]["suggested_minutes"] == normal_minutes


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
