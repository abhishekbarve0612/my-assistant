"""Telegram: one linked chat talks to Me and gets reminders; every other chat is turned away."""

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.core.contracts import OwnerContext
from assistant.telegram.service import (
    LINKED,
    PRIVATE,
    UNLINKED,
    TelegramBot,
    TelegramBridge,
    TelegramChannel,
    TelegramLinks,
    poll,
    split,
)

NOW = datetime(2026, 10, 23, 6, 0, tzinfo=UTC)
HEADERS = {"X-Assistant-Request": "1"}


class FakeBot:
    def __init__(self, batches=()):
        self.sent: list[tuple[int, str]] = []
        self.batches = list(batches)
        self.offsets: list[int | None] = []

    def send(self, chat_id, text):
        self.sent.append((chat_id, text))

    def typing(self, chat_id):
        pass

    def updates(self, offset, timeout=25):
        self.offsets.append(offset)
        return self.batches.pop(0) if self.batches else []


@pytest.fixture
def clock():
    return FrozenClock(NOW)


@pytest.fixture
def app(tmp_path, clock):
    return create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return OwnerContext(owner_id=services.identity.ensure_local_owner(), auth_session_id="t")


def message(text, chat_id=42, update_id=1, kind="private"):
    return {
        "update_id": update_id,
        "message": {
            "chat": {"id": chat_id, "type": kind},
            "text": text,
            "from": {"username": "ab"},
        },
    }


def bridge_for(services, bot):
    return TelegramBridge(bot, services.telegram_links, services.conversations, services.workspaces)


async def test_a_code_links_one_chat_and_strangers_are_turned_away(services, ctx):
    bot = FakeBot()
    bridge = bridge_for(services, bot)
    await bridge.handle(message("hello", chat_id=7))
    assert bot.sent == [(7, PRIVATE)]
    await bridge.handle(message("/start WRONGCODE", chat_id=7))
    code = services.telegram_links.new_code(ctx)["code"]
    await bridge.handle(message(f"/start {code}"))
    assert bot.sent[-1] == (42, LINKED)
    assert services.telegram_links.status(ctx)["username"] == "ab"
    # A code works once, and a group chat is never read.
    await bridge.handle(message(f"/start {code}", chat_id=8))
    assert bot.sent[-1] == (8, PRIVATE)
    await bridge.handle(message("hi", chat_id=42, kind="group"))
    assert len(bot.sent) == 4


async def test_an_expired_code_does_not_link(services, ctx, clock):
    bot = FakeBot()
    code = services.telegram_links.new_code(ctx)["code"]
    clock.set(NOW + timedelta(minutes=11))
    await bridge_for(services, bot).handle(message(f"/start {code}"))
    assert bot.sent == [(42, PRIVATE)] and not services.telegram_links.status(ctx)["linked"]


async def test_a_linked_chat_talks_to_the_me_conversation(services, ctx):
    bot = FakeBot()
    bridge = bridge_for(services, bot)
    code = services.telegram_links.new_code(ctx)["code"]
    await bridge.handle(message(f"/start {code}"))
    await bridge.handle(message("what's on today?", update_id=2))
    chat_id, reply = bot.sent[-1]
    assert chat_id == 42 and reply.strip()
    me = services.workspaces.find_personal_space(ctx)
    items = services.conversations.messages(ctx, me["thread"]["id"])["items"]
    assert [m["role"] for m in items] == ["user", "assistant"]
    assert items[0]["text"] == "what's on today?" and items[1]["text"] == reply
    await bridge.handle(message("/unlink", update_id=3))
    assert bot.sent[-1] == (42, UNLINKED) and not services.telegram_links.status(ctx)["linked"]


async def test_polling_moves_past_each_update(services, ctx):
    code = services.telegram_links.new_code(ctx)["code"]
    bot = FakeBot([[message(f"/start {code}", update_id=10)]])
    stop = asyncio.Event()
    bridge = bridge_for(services, bot)

    async def stop_soon():
        for _ in range(500):  # noqa: ASYNC110 - the fake bot has no event to wait on
            if bot.sent:
                break
            await asyncio.sleep(0.01)
        stop.set()

    await asyncio.wait_for(asyncio.gather(poll(bridge, stop), stop_soon()), 5)
    assert services.telegram_links.offset() == 11
    assert bot.offsets[0] is None


def test_reminders_reach_the_linked_chat_without_personal_titles(app, services, ctx):
    from assistant.reminders.models import Reminder

    links: TelegramLinks = services.telegram_links
    links.new_code(ctx)
    with services.workspaces.db.write() as conn:
        conn.execute(
            "INSERT INTO telegram_links (owner_id, chat_id, linked_at) VALUES (?, 42, ?)",
            (ctx.owner_id, NOW.isoformat()),
        )
        conn.execute(
            "INSERT INTO reminders (id, owner_id, target_kind, target_id, occurrence, title,"
            " is_action, on_calendar, due_at, original_due_at, state, created_at, updated_at)"
            " VALUES ('r1', ?, 'routine', 'x', 'o1', 'Gym at 7', 0, 0, ?, ?, 'delivered', ?, ?)",
            (ctx.owner_id, *[NOW.isoformat()] * 4),
        )
    bot = FakeBot()
    reminder = Reminder("r1", "routine", "x", NOW, "delivered", title="Gym at 7")
    assert TelegramChannel(services.workspaces.db, bot).deliver(reminder) == {"sent": 1}
    assert "Gym" not in bot.sent[0][1]


def test_routes_say_whether_it_is_set_up(app):
    client = TestClient(app, headers=HEADERS)
    assert client.get("/api/v1/telegram").json()["configured"] is False
    assert client.post("/api/v1/telegram/link-code").status_code == 409


def test_long_replies_are_split_at_paragraphs():
    text = ("a" * 3000) + "\n\n" + ("b" * 3000)
    parts = split(text)
    assert parts == ["a" * 3000, "b" * 3000]
    assert split("x" * 5000) == ["x" * 4096, "x" * 904]


def test_the_bot_client_speaks_the_bot_api():
    seen = []

    def handler(request):
        seen.append((request.url.path, json.loads(request.content)))
        return httpx2.Response(200, json={"ok": True, "result": []})

    bot = TelegramBot("123:abc", client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    assert bot.updates(5) == []
    bot.send(42, "hi")
    assert seen[0] == (
        "/bot123:abc/getUpdates",
        {"timeout": 10, "allowed_updates": ["message"], "offset": 5},
    )
    assert seen[1] == ("/bot123:abc/sendMessage", {"chat_id": 42, "text": "hi"})


def test_the_cli_prints_a_link_code(tmp_path, capsys, monkeypatch):
    from assistant.__main__ import main

    monkeypatch.setenv("ASSISTANT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ASSISTANT_TELEGRAM_BOT_TOKEN", "123:abc")
    main(["telegram-link"])
    assert "/start " in capsys.readouterr().out
    monkeypatch.setenv("ASSISTANT_TELEGRAM_BOT_TOKEN", "")
    with pytest.raises(SystemExit):
        main(["telegram-link"])


def test_the_server_polls_while_it_runs(tmp_path, monkeypatch):
    calls = []

    def fake_updates(self, offset, timeout=25):
        calls.append(offset)
        return []

    monkeypatch.setattr(TelegramBot, "updates", fake_updates)
    settings = Settings(data_dir=tmp_path, allowed_hosts=["testserver"], telegram_bot_token="1:x")
    with TestClient(create_app(settings)):
        for _ in range(100):
            if calls:
                break
            time.sleep(0.01)
    assert calls
