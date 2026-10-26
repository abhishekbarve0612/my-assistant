"""The Sunday summary of the week (scope review item 18): this week's check-in and the week in
numbers, sent once on Sunday evening to the linked Telegram chat."""

from datetime import UTC, datetime, timedelta

import pytest

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.core.contracts import OwnerContext
from assistant.telegram.digests import NOTE_WAIT, TelegramDigests

# Sunday 1 November 2026, 19:15 in Asia/Kolkata: after the default 19:00 check-in time.
SUNDAY = datetime(2026, 11, 1, 13, 45, tzinfo=UTC)


class FakeBot:
    def __init__(self):
        self.sent: list[tuple[int, str]] = []

    def send(self, chat_id, text):
        self.sent.append((chat_id, text))


@pytest.fixture
def clock():
    return FrozenClock(SUNDAY)


@pytest.fixture
def services(tmp_path, clock):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path), clock=clock)
    return app.state.services


@pytest.fixture
def ctx(services):
    owner = OwnerContext(owner_id=services.identity.ensure_local_owner(), auth_session_id="t")
    with services.workspaces.db.write() as conn:
        conn.execute(
            "INSERT INTO telegram_links (owner_id, chat_id, linked_at) VALUES (?, 42, ?)",
            (owner.owner_id, SUNDAY.isoformat()),
        )
    return owner


def week_of_practice(services, ctx, clock):
    db = services.workspaces.db
    workspace = services.workspaces.create(ctx, "Java", "w1")["id"]
    draft = ActionDraft(
        kind="todo", goal_id=None, title="Read about locks", reason="test", minutes=25,
        finish_condition="", smaller_version=None, origin_message_id=None, due_at=None,
    )  # fmt: skip
    action = services.coaching.create_on_request(ctx, workspace, draft, "a1")
    services.coaching.transition(ctx, action["id"], "completed", action["revision"], "t1")
    with db.write() as conn:
        # Three lab runs over two days this week, one last week.
        ago = [timedelta(days=2), timedelta(days=2, hours=1), timedelta(hours=1), timedelta(days=8)]
        for n, at in enumerate(SUNDAY - delta for delta in ago):
            conn.execute(
                "INSERT INTO lab_runs (id, owner_id, lab_id, workspace_id, params_json,"
                " outputs_json, verdicts_json, created_at) VALUES (?, ?, 'cache', ?, '{}', '{}',"
                " '{}', ?)",
                (f"l{n}", ctx.owner_id, workspace, at.isoformat()),
            )


def test_sunday_evening_sends_the_week_once(services, ctx, clock):
    week_of_practice(services, ctx, clock)
    bot = FakeBot()
    digests = TelegramDigests(services.workspaces.db, clock, bot)
    checkins = services.weekly_checkins
    assert digests.weekly(ctx, checkins, live_note=True) is False  # waiting for the note
    clock.set(SUNDAY + NOTE_WAIT)
    assert digests.weekly(ctx, checkins, live_note=True) is True
    text = bot.sent[0][1]
    assert text.startswith("📅 Your week")
    assert "Practice on 2 of 7 days" in text and "• 3 lab runs" in text
    assert "2 more than last week (1)." in text
    assert "✓ Read about locks" in text
    assert digests.weekly(ctx, checkins, live_note=False) is False and len(bot.sent) == 1


def test_not_before_sunday_evening_and_not_in_quiet_hours(services, ctx, clock):
    bot = FakeBot()
    digests = TelegramDigests(services.workspaces.db, clock, bot)
    clock.set(SUNDAY - timedelta(hours=1))  # 18:15 local
    assert digests.weekly(ctx, services.weekly_checkins, live_note=False) is False
    clock.set(SUNDAY - timedelta(days=1))  # Saturday
    assert digests.weekly(ctx, services.weekly_checkins, live_note=False) is False
    clock.set(SUNDAY)
    services.reminders.update_settings(ctx, {"quiet_start": "00:00", "quiet_end": "23:59"}, "q")
    assert digests.weekly(ctx, services.weekly_checkins, live_note=False) is False
    assert bot.sent == []


def test_a_quiet_week_still_gets_a_kind_line(services, ctx, clock):
    bot = FakeBot()
    digests = TelegramDigests(services.workspaces.db, clock, bot)
    assert digests.weekly(ctx, services.weekly_checkins, live_note=False)
    assert "No practice recorded this week" in bot.sent[0][1]
