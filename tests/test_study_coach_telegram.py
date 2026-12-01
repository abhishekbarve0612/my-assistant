from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.vault import EncryptedStudyVault
from assistant.telegram.service import TelegramBridge, TelegramLinks


class MemoryKeys:
    def __init__(self):
        self.values = {}

    def get(self, owner_id):
        return self.values.get(owner_id)

    def set(self, owner_id, key):
        self.values[owner_id] = key

    def delete(self, owner_id):
        self.values.pop(owner_id, None)


class FakeBot:
    def __init__(self):
        self.sent = []

    def send(self, chat_id, text):
        self.sent.append((chat_id, text))


def telegram_update(text, update_id):
    return {
        "update_id": update_id,
        "message": {
            "chat": {"id": 42, "type": "private"},
            "text": text,
            "from": {"username": "owner"},
        },
    }


async def test_study_command_records_checkin_without_treating_it_as_chat(db, owner, clock):
    coach = StudyCoachService(
        db,
        clock,
        EncryptedStudyVault(db, MemoryKeys(), clock.now),
    )
    setup = coach.setup(owner)
    coach.confirm_recovery(owner, setup["recovery_key"])
    track = coach.create_track(
        owner,
        {
            "title": "System design prep",
            "goal": "Prepare for a systems design interview",
            "target_date": "2026-11-21",
            "subscription_ids": [],
        },
        "track-1",
    )
    milestone = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Review caching",
            "finish_condition": "Explain a cache-invalidation trade-off",
            "minutes": 30,
        },
        "milestone-1",
    )
    coach.review_milestone(owner, milestone["id"], {"state": "accepted"}, "review-1")
    coach.settings(owner, {"availability": {"thu": 30}})

    bot = FakeBot()
    links = TelegramLinks(db, clock)
    bridge = TelegramBridge(bot, links, None, None, coach)
    code = links.new_code(owner)["code"]
    await bridge.handle(telegram_update(f"/start {code}", 1))
    await bridge.handle(telegram_update("/study stuck - the invalidation part lost me", 2))
    await bridge.handle(telegram_update("/study not today", 3))

    stuck, missed = coach.data(owner)["checkins"][-2:]
    assert (stuck["outcome"], stuck["reason"]) == ("not_done", "difficulty")
    assert stuck["note"] == "the invalidation part lost me"
    assert (missed["outcome"], missed["reason"]) == ("not_done", "time")
    assert missed["state"] == "not_today"
    assert "next note" in bot.sent[-1][1]
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
