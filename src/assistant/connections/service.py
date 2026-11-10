"""Connections: every outside service the assistant depends on, in one place (scope review
item 15). For each: whether it is set up, when it last worked, its last error, and how to fix
it, read from the records each feature already keeps. Free checks can be run on demand ("Test");
their results are kept in connection_checks (migration 1120).

Nothing here repairs anything or calls a paid service: model connections are judged by use.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

import httpx2

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

log = logging.getLogger(__name__)

TESTABLE = ("ollama", "speech", "calendar", "gmail", "telegram", "search")


@dataclass
class Ports:
    """What the tests reach; each is None when that connection isn't set up."""

    settings: object
    speech: object | None = None
    calendar: object | None = None
    mail: object | None = None
    telegram_bot: object | None = None
    searxng: object | None = None
    http: Callable[[str], int] | None = None


class Connections:
    def __init__(self, db: Database, clock: Clock, ports: Ports) -> None:
        self.db = db
        self.clock = clock
        self.ports = ports

    def status(self, ctx: OwnerContext) -> dict:
        settings = self.ports.settings
        with self.db.read() as conn:
            checks = {
                row["key"]: row
                for row in conn.execute(
                    "SELECT * FROM connection_checks WHERE owner_id = ?", (ctx.owner_id,)
                )
            }
            items = [
                self._models(conn, ctx, "conversation"),
                self._jobs(conn, ctx),
                _with_check(self._ollama(), checks),
                _with_check(self._speech(), checks),
                _with_check(self._calendar(conn, ctx), checks),
                _with_check(self._gmail(conn, ctx), checks),
                _with_check(self._telegram(conn, ctx), checks),
                self._push(conn, ctx),
                _with_check(self._search(), checks),
                self._editor(conn, ctx),
                self._backup(),
            ]
        problems = sum(1 for item in items if item["state"] == "problem")
        return {
            "mode": settings.provider_mode,
            "problems": problems,
            "connections": items,
        }

    # Each connection

    def _models(self, conn, ctx, tier: str) -> dict:
        settings = self.ports.settings
        last_ok = _last(conn, "model_calls", ctx, "outcome = 'ok' AND tier = ?", (tier,))
        last_bad = _last(conn, "model_calls", ctx, "outcome = 'failed' AND tier = ?", (tier,))
        model = conn.execute(
            "SELECT model FROM model_calls WHERE owner_id = ? AND tier = ?"
            " ORDER BY started_at DESC LIMIT 1",
            (ctx.owner_id, tier),
        ).fetchone()
        if settings.provider_mode == "demo":
            return _item(
                "chat_model",
                "Chat model",
                "off",
                "Demo mode: replies are placeholders.",
                fix="Set ASSISTANT_PROVIDER_MODE=live and choose a model (setup step 3).",
                link="/settings#settings-models",
            )
        state, summary = "untested", "No replies yet."
        if last_ok or last_bad:
            failing = bool(last_bad) and (not last_ok or last_bad > last_ok)
            state = "problem" if failing else "ok"
            name = model["model"] if model else "the model"
            summary = (
                f"The last reply from {name} failed." if failing else f"Replies come from {name}."
            )
        return _item(
            "chat_model",
            "Chat model",
            state,
            summary,
            last_ok,
            last_bad,
            fix="Check the model's key and limits, or pick another model.",
            link="/settings#settings-models",
        )

    def _jobs(self, conn, ctx) -> dict:
        last_ok = _last(conn, "jobs", ctx, "state = 'succeeded'", (), at="updated_at")
        bad = conn.execute(
            "SELECT kind, error_json, updated_at FROM jobs WHERE owner_id = ? AND state = 'failed'"
            " ORDER BY updated_at DESC LIMIT 1",
            (ctx.owner_id,),
        ).fetchone()
        failed = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE owner_id = ? AND state = 'failed'"
            " AND updated_at > COALESCE(?, '')",
            (ctx.owner_id, last_ok),
        ).fetchone()[0]
        error = None
        if bad:
            error = f"{bad['kind']}: {_message(bad['error_json'])}"
        if bad is None and last_ok is None:
            return _item("jobs", "Background work", "untested", "Nothing has run yet.")
        problem = bad is not None and (last_ok is None or bad["updated_at"] > last_ok)
        summary = (
            f"{failed} background job{'s' if failed != 1 else ''} failed since the last"
            " one that worked."
            if problem
            else "Background jobs are finishing."
        )
        return _item(
            "jobs",
            "Background work",
            "problem" if problem else "ok",
            summary,
            last_ok,
            bad["updated_at"] if bad else None,
            error,
            fix="Often the light or background model: a small local model can't return"
            " the required format. Choose a cloud model for that tier in .env.",
            link="/settings#settings-models",
        )

    def _ollama(self) -> dict:
        settings = self.ports.settings
        uses = [
            name
            for name, value in (
                ("search by meaning", settings.embeddings_model != "off"),
                (
                    "models",
                    any(
                        "ollama" in (m or "")
                        for m in (
                            settings.conversation_model,
                            settings.background_model,
                            settings.light_model,
                            settings.grading_model,
                            settings.primary_model,
                        )
                    ),
                ),
            )
            if value
        ]
        if not uses:
            return _item("ollama", "Ollama (local models)", "off", "Not used.", testable=True)
        return _item(
            "ollama",
            "Ollama (local models)",
            "untested",
            f"Used for {' and '.join(uses)} at {settings.ollama_url}.",
            testable=True,
            fix="Open the Ollama app, then `ollama pull nomic-embed-text`.",
        )

    def _speech(self) -> dict:
        speech = self.ports.speech
        if speech is None or not speech.configured:
            return _item(
                "speech",
                "Voice (speech server)",
                "off",
                "Off: read-aloud uses the browser's voice, and live voice is unavailable.",
                fix="Setup step 10: start mlx-audio and set ASSISTANT_SPEECH=local.",
                link="/settings#settings-voice",
                testable=True,
            )
        return _item(
            "speech",
            "Voice (speech server)",
            "untested",
            f"At {speech.config.url}.",
            fix="Start it: `mlx_audio.server --host 127.0.0.1 --port 8880`.",
            link="/settings#settings-voice",
            testable=True,
        )

    def _calendar(self, conn, ctx) -> dict:
        link = conn.execute(
            "SELECT state FROM calendar_links WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone()
        if link is None or link["state"] != "connected":
            return _item(
                "calendar",
                "Google Calendar",
                "off",
                "Not connected.",
                fix="Connect it in Calendar settings.",
                link="/settings#settings-google-calendar",
                testable=True,
            )
        synced = conn.execute(
            "SELECT MAX(synced_at) FROM calendar_events WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone()[0]
        return _item(
            "calendar",
            "Google Calendar",
            "ok" if synced else "untested",
            "Connected; reminders are mirrored to the Assistant calendar.",
            synced,
            testable=True,
        )

    def _gmail(self, conn, ctx) -> dict:
        try:
            link = conn.execute(
                "SELECT state, problem, problem_at, last_scan_at FROM mail_links"
                " WHERE owner_id = ?",
                (ctx.owner_id,),
            ).fetchone()
        except sqlite3.OperationalError:
            link = None
        if link is None or link["state"] == "pending":
            return _item(
                "gmail",
                "Gmail (one label)",
                "off",
                "Not connected.",
                link="/settings#settings-gmail",
                testable=True,
            )
        if link["problem"] or link["state"] == "needs_reconnect":
            return _item(
                "gmail",
                "Gmail (one label)",
                "problem",
                link["problem"] or "Google asked to sign in again.",
                link["last_scan_at"],
                link["problem_at"],
                link["problem"],
                fix="Follow the note, then choose Check now in Mail settings.",
                link="/settings#settings-gmail",
                testable=True,
            )
        return _item(
            "gmail",
            "Gmail (one label)",
            "ok" if link["last_scan_at"] else "untested",
            "Connected; checked every hour.",
            link["last_scan_at"],
            link="/settings#settings-gmail",
            testable=True,
        )

    def _telegram(self, conn, ctx) -> dict:
        if self.ports.telegram_bot is None:
            return _item(
                "telegram",
                "Telegram",
                "off",
                "No bot token set.",
                fix="Setup step 11: ASSISTANT_TELEGRAM_BOT_TOKEN from @BotFather.",
                testable=True,
            )
        linked = conn.execute(
            "SELECT 1 FROM telegram_links WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone()
        sent = conn.execute(
            "SELECT MAX(sent_at) FROM telegram_sent WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone()[0]
        if not linked:
            return _item(
                "telegram",
                "Telegram",
                "problem",
                "The bot is set up but no chat is linked.",
                fix="Run `python -m assistant telegram-link` and send the code to your bot.",
                testable=True,
            )
        return _item(
            "telegram",
            "Telegram",
            "ok" if sent else "untested",
            "Linked: chat, reminders and daily messages.",
            sent,
            testable=True,
        )

    def _push(self, conn, ctx) -> dict:
        row = conn.execute(
            "SELECT COUNT(*) AS n, MAX(last_success_at) AS ok, MAX(failure_count) AS failures"
            " FROM push_subscriptions WHERE owner_id = ?",
            (ctx.owner_id,),
        ).fetchone()
        if not row["n"]:
            return _item(
                "phone_push",
                "Phone notifications",
                "off",
                "No phone has subscribed.",
                fix="Setup step 8: add the app to your Home Screen and allow notifications.",
                link="/settings#settings-phone-notifications",
            )
        failing = (row["failures"] or 0) >= 3
        return _item(
            "phone_push",
            "Phone notifications",
            "problem" if failing else "ok",
            f"{row['n']} device{'s' if row['n'] != 1 else ''} subscribed.",
            row["ok"],
            fix="Open the app on the phone and turn notifications on again." if failing else None,
        )

    def _search(self) -> dict:
        settings = self.ports.settings
        engines = [
            name
            for name, on in (
                ("SearXNG", bool(settings.searxng_url)),
                ("Tavily", bool(settings.tavily_api_key)),
                ("Brave", bool(settings.brave_api_key)),
            )
            if on
        ]
        if not engines:
            return _item(
                "search",
                "Web search",
                "off",
                "No search engine set up.",
                fix="Setup: SearXNG in Docker is free (ASSISTANT_SEARXNG_URL).",
                link="/settings#settings-web-research",
                testable=True,
            )
        return _item(
            "search",
            "Web search",
            "untested",
            "In order: " + ", ".join(engines) + ".",
            link="/settings#settings-web-research",
            testable=True,
        )

    def _editor(self, conn, ctx) -> dict:
        row = conn.execute(
            "SELECT COUNT(*) AS n, MAX(last_used_at) AS used FROM ide_devices"
            " WHERE owner_id = ? AND paired_at IS NOT NULL AND revoked_at IS NULL",
            (ctx.owner_id,),
        ).fetchone()
        if not row["n"]:
            return _item(
                "editor",
                "Editor link",
                "off",
                "No editor paired.",
                link="/settings#settings-editors",
            )
        return _item(
            "editor",
            "Editor link",
            "ok" if row["used"] else "untested",
            "Paired." if row["used"] else "Paired, but no folder linked yet.",
            row["used"],
            link="/settings#settings-editors",
        )

    def _backup(self) -> dict:
        from assistant.lifecycle import nightly

        settings = self.ports.settings
        state, summary = nightly.health(settings, self.clock.now())
        info = nightly.state(settings)
        return _item(
            "backup",
            "Nightly backup",
            state,
            summary,
            info["last_at"],
            info["last_error_at"],
            info["last_error"],
            fix="Check the backup folder exists and has space, then use Back up now."
            if state == "problem"
            else "Set ASSISTANT_BACKUP_DIR to a folder, or leave it unset for data/backups.",
            link="/settings#settings-backups",
        )

    # Tests

    async def test(self, ctx: OwnerContext, key: str) -> dict:
        """Run the free check for `key`, keep the result, and return the connection."""
        if key not in TESTABLE:
            raise DomainError("invalid", "That connection has no test; it is judged by use.")
        try:
            await self._probe(ctx, key)
            error = None
        except DomainError as exc:
            if exc.code == "not_set_up":
                raise
            error = exc.message
        except Exception as exc:  # noqa: BLE001 - any failure is the answer the owner needs
            error = _describe(exc)
        self._record(ctx, key, error)
        found = next(c for c in self.status(ctx)["connections"] if c["key"] == key)
        return {**found, "tested": {"ok": error is None, "error": error}}

    async def _probe(self, ctx: OwnerContext, key: str) -> None:
        import asyncio

        ports = self.ports
        if key == "speech":
            if ports.speech is None or not ports.speech.configured:
                raise DomainError("not_set_up", "Voice isn't set up, so there is nothing to test.")
            status = await ports.speech.status()
            if not status["reachable"]:
                raise DomainError("unreachable", "The speech server isn't answering.")
        elif key == "ollama":
            http = ports.http or _get
            code = await asyncio.to_thread(
                http, ports.settings.ollama_url.rstrip("/") + "/api/tags"
            )
            if code != 200:
                raise DomainError("unreachable", f"Ollama answered {code}.")
        elif key == "calendar":
            port = ports.calendar.port_factory(ctx) if ports.calendar else None
            if port is None:
                raise DomainError("not_set_up", "Google Calendar isn't connected.")
            await asyncio.to_thread(port.ensure_calendar)
        elif key == "gmail":
            factory = ports.mail.port_factory if ports.mail else None
            port = factory(ctx) if factory else None
            if port is None:
                raise DomainError("not_set_up", "Gmail isn't connected.")
            await asyncio.to_thread(port.labels)
        elif key == "telegram":
            if ports.telegram_bot is None:
                raise DomainError("not_set_up", "No Telegram bot token is set.")
            await asyncio.to_thread(ports.telegram_bot.me)
        elif key == "search":
            if ports.searxng is None:
                raise DomainError(
                    "not_set_up", "Only SearXNG has a free test; paid engines are judged by use."
                )
            await ports.searxng.search("test")

    def _record(self, ctx: OwnerContext, key: str, error: str | None) -> None:
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            if error is None:
                conn.execute(
                    "INSERT INTO connection_checks (owner_id, key, ok_at) VALUES (?, ?, ?)"
                    " ON CONFLICT(owner_id, key) DO UPDATE SET ok_at = excluded.ok_at",
                    (ctx.owner_id, key, now),
                )
            else:
                conn.execute(
                    "INSERT INTO connection_checks (owner_id, key, error_at, error)"
                    " VALUES (?, ?, ?, ?) ON CONFLICT(owner_id, key) DO UPDATE SET"
                    " error_at = excluded.error_at, error = excluded.error",
                    (ctx.owner_id, key, now, error[:500]),
                )


def _item(
    key: str,
    label: str,
    state: str,
    summary: str,
    last_ok_at: str | None = None,
    last_error_at: str | None = None,
    last_error: str | None = None,
    *,
    fix: str | None = None,
    link: str | None = None,
    testable: bool = False,
) -> dict:
    return {
        "key": key,
        "label": label,
        "state": state,
        "summary": summary,
        "last_ok_at": last_ok_at,
        "last_error_at": last_error_at,
        "last_error": last_error,
        "fix": fix if state in ("problem", "off", "untested") else None,
        "link": link,
        "testable": testable and state != "off",
    }


def _with_check(item: dict, checks: dict) -> dict:
    """Fold the latest test into what the records say. The newest of the two wins."""
    check = checks.get(item["key"])
    if check is None or item["state"] == "off":
        return item
    ok_at = max(filter(None, (item["last_ok_at"], check["ok_at"])), default=None)
    error_at = max(filter(None, (item["last_error_at"], check["error_at"])), default=None)
    item = {**item, "last_ok_at": ok_at, "last_error_at": error_at}
    if check["error_at"] and check["error_at"] == error_at:
        item["last_error"] = check["error"]
    if error_at and (not ok_at or error_at > ok_at):
        item["state"] = "problem"
    elif ok_at and item["state"] in ("untested", "ok"):
        item["state"] = "ok"
    return item


def _last(conn, table: str, ctx, where: str, args: tuple, at: str = "started_at") -> str | None:
    return conn.execute(
        f"SELECT MAX({at}) FROM {table} WHERE owner_id = ? AND {where}", (ctx.owner_id, *args)
    ).fetchone()[0]


def _message(error_json: str | None) -> str:
    try:
        data = json.loads(error_json or "{}")
    except ValueError:
        return "failed"
    return str(data.get("message") or data.get("code") or "failed")[:300]


def _describe(exc: Exception) -> str:
    if isinstance(exc, httpx2.ConnectError | ConnectionError):
        return "Couldn't connect: is it running?"
    text = str(exc).strip() or exc.__class__.__name__
    return text[:300]


def _get(url: str) -> int:
    return httpx2.get(url, timeout=3.0).status_code
