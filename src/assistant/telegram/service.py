"""Telegram: talk to the assistant and get reminders in a private chat with your own bot.

The owner makes a bot with @BotFather and puts its token in ASSISTANT_TELEGRAM_BOT_TOKEN.
The app reads the bot's messages by long polling, so no public URL or webhook is needed
and it works from the Mac behind any network.

Only one chat is ever accepted: the owner asks the app for a one-time link code
(`POST /telegram/link-code`, valid ten minutes) and sends `/start <code>` to the bot. Every
other chat gets one line saying the bot is private, and nothing it sends is read further.

A linked chat talks to the Me conversation: each message starts a turn in the mentor
thread, the same one the app shows, and the finished reply is sent back. Reminders reach
the chat through `TelegramChannel`, beside in-app and push delivery; personal reminders
show no title, as on a lock screen.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import secrets
import sqlite3
from datetime import datetime, timedelta

import httpx2

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

log = logging.getLogger(__name__)

API = "https://api.telegram.org"
CODE_MINUTES = 10
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I/L to mistype
CODE_LENGTH = 8
# Short enough that stopping the app never waits long on an open poll.
POLL_SECONDS = 10
# Telegram's limit for one message.
MAX_MESSAGE = 4096
PRIVATE = "This is a private assistant. It only talks to its owner."
LINKED = "Linked. Messages here go to your Me conversation, and reminders will arrive here."
HELP = (
    "Write to me as you would in the app's Me conversation: ask for a reminder, what's on "
    "today, or just talk. Study check-ins: /study done, /study partial, /study not today, "
    "or /study stuck, optionally followed by a few words about why. /study pause and "
    "/study resume stop and restart study notes. /unlink stops this chat."
)
STUDY_COMMANDS = {
    "done": ("done", "none"),
    "completed": ("done", "none"),
    "partial": ("partial", "none"),
    "not today": ("not_done", "time"),
    "not_today": ("not_done", "time"),
    "stuck": ("not_done", "difficulty"),
    "blocked": ("not_done", "difficulty"),
    "too much": ("not_done", "too_much"),
    "too_much": ("not_done", "too_much"),
}
UNLINKED = "Unlinked. This chat no longer reaches the assistant."
BUSY = "One moment, I'm still answering your last message."
FAILED = "I couldn't answer that just now. Try again in a bit, or use the app."


def _redact_bot_request(record: logging.LogRecord) -> bool:
    args = record.args
    if (
        isinstance(args, tuple) and len(args) >= 2
        and isinstance(record.msg, str) and record.msg.startswith("HTTP Request:")
    ):
        prefix = f"{API}/bot"
        url = str(args[1])
        if url.startswith(prefix):
            endpoint = url.removeprefix(prefix).partition("/")[2].partition("?")[0]
            record.args = (args[0], f"{prefix}[redacted]/{endpoint}", *args[2:])
    return True


class TelegramBot:
    """The few Bot API calls the app uses, over HTTPS."""

    def __init__(self, token: str, client: httpx2.Client | None = None) -> None:
        logging.getLogger("httpx2").addFilter(_redact_bot_request)
        self._base = f"{API}/bot{token}"
        self._client = client or httpx2.Client(
            timeout=httpx2.Timeout(POLL_SECONDS + 10, connect=10.0)
        )

    def _call(self, method: str, payload: dict) -> object:
        response = self._client.post(f"{self._base}/{method}", json=payload)
        data = response.json()
        if not data.get("ok"):
            raise DomainError("telegram_error", str(data.get("description", "Telegram refused.")))
        return data["result"]

    def updates(self, offset: int | None, timeout: int = POLL_SECONDS) -> list[dict]:
        payload: dict = {"timeout": timeout, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        return list(self._call("getUpdates", payload))  # type: ignore[arg-type]

    def send(self, chat_id: int, text: str) -> None:
        for part in split(text):
            self._call("sendMessage", {"chat_id": chat_id, "text": part})

    def typing(self, chat_id: int) -> None:
        self._call("sendChatAction", {"chat_id": chat_id, "action": "typing"})

    def me(self) -> dict:
        return dict(self._call("getMe", {}))  # type: ignore[arg-type]


def split(text: str, limit: int = MAX_MESSAGE) -> list[str]:
    """Text in parts Telegram accepts, broken at paragraph or line ends where possible."""
    text = text.strip() or "…"
    parts = []
    while len(text) > limit:
        cut = max(text.rfind("\n\n", 0, limit), text.rfind("\n", 0, limit))
        cut = cut if cut > limit // 2 else limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [*parts, text]


def _hash(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


class TelegramLinks:
    """Which chat belongs to the owner, the one-time codes that link it, and the poll offset."""

    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def new_code(self, ctx: OwnerContext) -> dict:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        expires = self.clock.now() + timedelta(minutes=CODE_MINUTES)
        with self.db.write() as conn:
            conn.execute("DELETE FROM telegram_codes WHERE owner_id = ?", (ctx.owner_id,))
            conn.execute(
                "INSERT INTO telegram_codes (code_hash, owner_id, expires_at) VALUES (?, ?, ?)",
                (_hash(code), ctx.owner_id, stamp(expires)),
            )
        return {"code": code, "expires_at": stamp(expires), "send": f"/start {code}"}

    def redeem(self, code: str, chat_id: int, username: str | None) -> str | None:
        """The owner a valid code belongs to, now linked to this chat; None if not valid."""
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT owner_id, expires_at FROM telegram_codes WHERE code_hash = ?",
                (_hash(code),),
            ).fetchone()
            if row is None:
                return None
            conn.execute("DELETE FROM telegram_codes WHERE code_hash = ?", (_hash(code),))
            if datetime.fromisoformat(row["expires_at"]) < self.clock.now():
                return None
            conn.execute("DELETE FROM telegram_links WHERE chat_id = ?", (chat_id,))
            conn.execute(
                "INSERT INTO telegram_links (owner_id, chat_id, username, linked_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT (owner_id) DO UPDATE SET"
                " chat_id = excluded.chat_id, username = excluded.username,"
                " linked_at = excluded.linked_at",
                (row["owner_id"], chat_id, username, stamp(self.clock.now())),
            )
            return row["owner_id"]

    def owner_of(self, chat_id: int) -> str | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT owner_id FROM telegram_links WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        return row["owner_id"] if row else None

    def chat_of(self, owner_id: str) -> int | None:
        with self.db.read() as conn:
            return linked_chat(conn, owner_id)

    def status(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT username, linked_at FROM telegram_links WHERE owner_id = ?",
                (ctx.owner_id,),
            ).fetchone()
        return {
            "linked": row is not None,
            "username": row["username"] if row else None,
            "linked_at": row["linked_at"] if row else None,
        }

    def unlink(self, owner_id: str) -> None:
        with self.db.write() as conn:
            conn.execute("DELETE FROM telegram_links WHERE owner_id = ?", (owner_id,))

    def offset(self) -> int | None:
        with self.db.read() as conn:
            row = conn.execute("SELECT update_offset FROM telegram_state WHERE id = 1").fetchone()
        return row["update_offset"] if row else None

    def set_offset(self, value: int) -> None:
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO telegram_state (id, update_offset) VALUES (1, ?)"
                " ON CONFLICT (id) DO UPDATE SET update_offset = excluded.update_offset",
                (value,),
            )


def linked_chat(conn: sqlite3.Connection, owner_id: str) -> int | None:
    row = conn.execute(
        "SELECT chat_id FROM telegram_links WHERE owner_id = ?", (owner_id,)
    ).fetchone()
    return row["chat_id"] if row else None


class TelegramBridge:
    """Turns chat messages into Me turns and sends the replies back."""

    def __init__(
        self, bot: TelegramBot, links: TelegramLinks, conversations, workspaces, study_coach=None
    ) -> None:
        self.bot = bot
        self.links = links
        self.conversations = conversations
        self.workspaces = workspaces
        self.study_coach = study_coach
        self._busy: set[int] = set()

    async def handle(self, update: dict) -> None:
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        text = (message.get("text") or "").strip()
        chat_id = chat.get("id")
        if chat.get("type") != "private" or not isinstance(chat_id, int) or not text:
            return
        owner = self.links.owner_of(chat_id)
        if text.startswith("/start"):
            code = text.removeprefix("/start").strip()
            if owner is None and code:
                username = (message.get("from") or {}).get("username")
                owner = await asyncio.to_thread(self.links.redeem, code, chat_id, username)
            await self._send(chat_id, LINKED if owner else PRIVATE)
            return
        if owner is None:
            await self._send(chat_id, PRIVATE)
            return
        if text == "/help":
            await self._send(chat_id, HELP)
            return
        if text == "/unlink":
            self.links.unlink(owner)
            await self._send(chat_id, UNLINKED)
            return
        command = text.split(maxsplit=1)[0].split("@", 1)[0].lower()
        if command == "/study":
            answer = await asyncio.to_thread(self._study_checkin, owner, text, update["update_id"])
            if answer is not None:
                await self._send(chat_id, answer)
                return
            # Free text after /study goes to the chat, which the coach reads as dated history.
            text = text.split(maxsplit=1)[1].strip()
        if chat_id in self._busy:
            await self._send(chat_id, BUSY)
            return
        self._busy.add(chat_id)
        try:
            answer = await self.reply(owner, text, update["update_id"], chat_id)
            await self._send(chat_id, answer)
        finally:
            self._busy.discard(chat_id)

    async def reply(self, owner_id: str, text: str, update_id: int, chat_id: int) -> str:
        ctx = OwnerContext(owner_id=owner_id, auth_session_id="telegram")
        me = self.workspaces.personal_space(ctx, f"telegram:me:{owner_id}")
        try:
            await asyncio.to_thread(self.bot.typing, chat_id)
        except Exception:  # noqa: BLE001 - the typing dots are cosmetic
            pass
        try:
            turn = self.conversations.start(ctx, me["thread"]["id"], text, f"telegram:{update_id}")
        except DomainError as exc:
            return exc.message
        answer, ended = "", None
        async for event in self.conversations.events(ctx, turn["turn_id"]):
            if event["type"] == "completed":
                answer = event["payload"].get("text", "")
                ended = "completed"
            elif event["type"] in {"error", "stopped"}:
                answer = event["payload"].get("text", "")
                ended = event["type"]
        if ended != "completed" and not answer.strip():
            return FAILED
        return answer

    async def _send(self, chat_id: int, text: str) -> None:
        await asyncio.to_thread(self.bot.send, chat_id, text)

    def _study_checkin(self, owner_id: str, text: str, update_id: int) -> str | None:
        if self.study_coach is None:
            return "Study Coach is not available in this app."
        words = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) == 2 else ""
        lowered = words.casefold()
        state = next(
            (
                key for key in sorted([*STUDY_COMMANDS, "pause", "resume"], key=len, reverse=True)
                if lowered == key or lowered.startswith(f"{key} ")
            ),
            None,
        )
        if state is None and words:
            return None
        if state is None:
            return "Use /study done, partial, not today, stuck, pause, or resume."
        note = words[len(state):].strip(" -:,.")
        ctx = OwnerContext(owner_id=owner_id, auth_session_id="telegram")
        if state in {"pause", "resume"}:
            try:
                tracks = self.study_coach.data(ctx)["tracks"]
                eligible = (
                    {"active", "replan_needed"} if state == "pause" else {"paused", "replan_needed"}
                )
                matching = [track for track in tracks if track["status"] in eligible]
                if len(matching) != 1:
                    return "Open Study Coach to choose a track."
                self.study_coach.update_track(
                    ctx,
                    matching[0]["id"],
                    {"status": "paused" if state == "pause" else "active"},
                    f"telegram-study:{update_id}",
                )
                return "Study notes paused." if state == "pause" else "Study notes resumed."
            except DomainError as exc:
                return exc.message
        outcome, reason = STUDY_COMMANDS[state]
        try:
            plan = self.study_coach.today(ctx)
            track = plan["track"]
            if track is None:
                return (
                    "There is no active study track to check in against. "
                    "Open Study Coach to set one up."
                )
            self.study_coach.record_report(
                ctx,
                track_id=track["id"],
                outcome=outcome,
                reason=reason,
                reason_text=note,
                source="telegram",
                local_date=plan["local_date"],
                request_id=f"telegram-study:{update_id}",
            )
        except DomainError as exc:
            return exc.message
        return "Got it. Your coach will take that into the next note."

async def poll(bridge: TelegramBridge, stop: asyncio.Event) -> None:
    """Read the bot's messages until `stop`, one long poll at a time, backing off on errors."""
    delay = 1.0
    while not stop.is_set():
        try:
            offset = bridge.links.offset()
            updates = await asyncio.to_thread(bridge.bot.updates, offset)
            delay = 1.0
        except Exception as exc:  # noqa: BLE001 - network or Telegram trouble: wait and retry
            log.warning("telegram poll failed: %s", exc)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), delay)
            delay = min(delay * 2, 300.0)
            continue
        for update in updates:
            # Move past it first, so one bad message can never jam the chat.
            bridge.links.set_offset(update["update_id"] + 1)
            try:
                await bridge.handle(update)
            except Exception:  # noqa: BLE001
                log.exception("telegram update %s failed", update.get("update_id"))


class TelegramChannel:
    """Reminder delivery to the linked chat. Quiet hours and the daily cap are applied by
    the scheduler before any channel delivers."""

    name = "telegram"

    def __init__(self, db: Database, bot: TelegramBot) -> None:
        self.db = db
        self.bot = bot

    def deliver(self, reminder) -> dict:
        from assistant.companion.push import is_personal, reminder_message

        with self.db.read() as conn:
            row = conn.execute(
                "SELECT owner_id FROM reminders WHERE id = ?", (reminder.id,)
            ).fetchone()
            if row is None:
                return {"sent": 0}
            chat_id = linked_chat(conn, row["owner_id"])
            personal = is_personal(conn, reminder)
        if chat_id is None:
            return {"sent": 0}
        message = reminder_message(reminder, personal=personal)
        self.bot.send(chat_id, f"⏰ {message['title']}\n{message['body']}")
        return {"sent": 1}

    def withdraw(self, reminder) -> None:
        return None


def build_bot(settings) -> TelegramBot | None:
    token = settings.telegram_bot_token
    value = token.get_secret_value().strip() if token else ""
    return TelegramBot(value) if value else None
