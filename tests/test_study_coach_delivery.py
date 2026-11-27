from datetime import UTC, datetime

import pytest

from assistant.core.contracts import DomainError
from assistant.study_coach.delivery import StudyCoachDeliveries, _current_kind
from assistant.study_coach.email import StudyEmailService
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


class FakeTelegram:
    def __init__(self, fail=False):
        self.messages = []
        self.fail = fail

    def send(self, chat_id, text):
        self.messages.append((chat_id, text))
        if self.fail:
            raise TimeoutError("response lost after send")


def initialized_coach(db, clock, owner):
    coach = StudyCoachService(db, clock, EncryptedStudyVault(db, MemoryKeys(), clock.now))
    setup = coach.setup(owner)
    coach.confirm_recovery(owner, setup["recovery_key"])
    track = coach.create_track(
        owner,
        {
            "title": "System design prep",
            "goal": "Prepare for a systems design interview",
            "target_date": "2026-11-21",
            "weekly_minutes": 300,
            "subscription_ids": [],
        },
        "track-1",
    )
    proposal = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Review caching",
            "finish_condition": "Explain a cache-invalidation trade-off",
            "minutes": 45,
        },
        "milestone-1",
    )
    coach.review_milestone(owner, proposal["id"], {"state": "accepted"}, "review-1")
    coach.settings(
        owner,
        {
            "enabled": True,
            "channels": {"telegram": True, "email": False},
            "availability": {"thu": 60},
        },
    )
    with db.write() as conn:
        conn.execute(
            "INSERT INTO telegram_links (owner_id, chat_id, linked_at) VALUES (?, 42, ?)",
            (owner.owner_id, clock.now().isoformat()),
        )
    return coach


def deliveries_for(db, clock, coach, telegram):
    email = StudyEmailService(db, clock, coach)
    return StudyCoachDeliveries(db, clock, coach, email, telegram, "http://127.0.0.1:8000")


def test_schedule_selects_only_the_current_message_after_sleep():
    assert _current_kind(datetime.strptime("07:59", "%H:%M").time(), "08:00", "20:00") is None
    assert _current_kind(datetime.strptime("08:00", "%H:%M").time(), "08:00", "20:00") == "morning"
    assert _current_kind(datetime.strptime("20:00", "%H:%M").time(), "08:00", "20:00") == "evening"


def test_repeated_worker_ticks_send_once_and_telegram_has_checkin_commands(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    assert len(telegram.messages) == 1
    assert telegram.messages[0][0] == 42
    assert "Review caching" in telegram.messages[0][1]
    assert "/study completed" not in telegram.messages[0][1]
    assert coach.deliveries(owner)[0]["state"] == "sent"


def test_uncertain_telegram_send_is_not_retried_and_unknown_cannot_be_manual_retry(
    db, clock, owner
):
    coach = initialized_coach(db, clock, owner)
    telegram = FakeTelegram(fail=True)
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    records = coach.deliveries(owner)
    assert len(telegram.messages) == 1
    assert len(records) == 1 and records[0]["state"] == "unknown"
    with pytest.raises(DomainError, match="unknown send is never retried"):
        deliveries.retry(owner, records[0]["id"], "retry-unknown-1")


def test_after_both_windows_only_evening_catchup_is_sent(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)
    after_both = datetime(2026, 10, 22, 16, 0, tzinfo=UTC)

    deliveries.tick_owner(owner, after_both)

    assert len(telegram.messages) == 1
    assert "How did it go" in telegram.messages[0][1]
    assert "/study partial" in telegram.messages[0][1]
    assert coach.deliveries(owner)[0]["kind"] == "evening"


def test_quiet_hours_defer_delivery_until_they_end(db, clock, owner):
    coach = initialized_coach(db, clock, owner)
    coach.settings(owner, {"availability": {"thu": 60, "fri": 60}})
    telegram = FakeTelegram()
    deliveries = deliveries_for(db, clock, coach, telegram)

    deliveries.tick_owner(owner, datetime(2026, 10, 22, 17, 0, tzinfo=UTC))
    assert telegram.messages == []
    assert coach.deliveries(owner) == []

    deliveries.tick_owner(owner, datetime(2026, 10, 23, 2, 30, tzinfo=UTC))
    assert len(telegram.messages) == 1
    assert coach.deliveries(owner)[0]["kind"] == "morning"
