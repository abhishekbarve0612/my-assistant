"""Conversation turns: start, stream, stop, reconnect, and recovery after a restart.

A turn is created with its user message and an `accepted` event in one transaction, keyed
by the request ID, so a retried start returns the same turn and never a second one. Only
one turn per thread can be running (a partial unique index backs the check). The reply is
produced by a background task; every event it emits is stored before any reader sees it,
and readers resume from a sequence number by reading stored rows. Reconnecting therefore
never calls the model again.

Paid model calls are quoted, reserved on the current study session before dispatch, and
reconciled from reported usage afterwards. A call whose usage never arrives (a stop, a
crash, a cut stream) keeps its whole reservation charged.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, get_args
from zoneinfo import ZoneInfo

from assistant.agent import care, modes
from assistant.agent.contracts import (
    ModelMessage,
    ModelPort,
    ModelRequest,
    SystemBlock,
    ToolDefinition,
    is_live,
    model_for,
)
from assistant.agent.costs import charge_from_usage, upper_bound_microusd
from assistant.agent.policies import for_role, reply_tokens
from assistant.agent.prompts import prompt, spoken_text, volatile_text
from assistant.agent.trace import TraceStore
from assistant.conversations import events
from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.usage.service import BudgetService, StudySessions, UsageOutcome
from assistant.voice.settings import VoiceSettings
from assistant.workspaces.service import SettingsService, ThreadRole

log = logging.getLogger(__name__)

MAX_MESSAGE_CHARS = 20_000
# Messages of history sent with each turn. Context packing (agent/context.py) refines this.
HISTORY_LIMIT = 40
# Older messages are dropped this many at a time, so the window's start stays put for several
# turns and the provider can keep reading the history from its cache (V4 task H2).
HISTORY_BLOCK = 10
# After a stop, how long the model stream may keep running so late usage can be recorded.
STOP_GRACE_SECONDS = 2.0
# How often a reader rechecks the database if no in-process wake-up arrives.
POLL_SECONDS = 0.5


def history_start(total: int) -> int:
    """Index of the first message sent: at most HISTORY_LIMIT are sent, and the start moves
    forward HISTORY_BLOCK messages at a time rather than one per message."""
    over = total - HISTORY_LIMIT
    return 0 if over <= 0 else -(-over // HISTORY_BLOCK) * HISTORY_BLOCK


# What the turn runner gets to build and stream a reply.
Runner = Callable[["TurnHandle"], Awaitable[None]]
# Extra slow/volatile system text for a turn (About me, bookmark, retrieved context):
# fn(ctx, workspace_id, thread_id, role, query) -> (slow, volatile). See agent/context.py.
ContextLayers = Callable[[OwnerContext, str, str, str, str], tuple[str, str]]


def _no_context(
    ctx: OwnerContext, workspace_id: str, thread_id: str, role: str, query: str
) -> tuple[str, str]:
    return "", ""


@dataclass
class CallResult:
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    stop_reason: str | None = None
    failure: dict | None = None
    stopped: bool = False
    timed_out: bool = False
    usage: dict | None = None
    # The provider's full assistant content, when it reports one (see ModelEvent).
    content: list[dict] | None = None


ReplyHook = Callable[[sqlite3.Connection, OwnerContext, Any, str, str], None]


class ConversationService:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        *,
        models: dict[str, ModelPort],
        study_sessions: StudySessions,
        budgets: BudgetService,
        settings: SettingsService,
        runner: Runner | None = None,
        context_layers: ContextLayers = _no_context,
        on_turn_start: Callable[[OwnerContext, str], None] | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.models = models
        self.study_sessions = study_sessions
        self.budgets = budgets
        self.settings = settings
        self.runner: Runner = runner or direct_chat
        self.context_layers = context_layers
        # Called with (ctx, workspace_id) when a new turn starts, e.g. so continuity knows
        # which workspaces a study session used.
        self.on_turn_start = on_turn_start
        # Checks a new turn must pass, called with (ctx, thread) before it is created; each
        # may raise a DomainError (an interview that has ended refuses new messages).
        self.before_turn: list[Callable[[OwnerContext, dict], None]] = []
        # Called inside the transaction that saves a reply, with (conn, ctx, turn row,
        # message id, reply text): memory notes which remembered items the reply used.
        self.after_reply: list[ReplyHook] = []
        # The drill (drill/service.py) answers turns in Drill mode instead of the chat model.
        self.drill = None
        self._tasks: dict[str, asyncio.Task] = {}
        self._stops: dict[str, asyncio.Event] = {}
        self._signals: dict[str, asyncio.Event] = {}
        # What each running turn's tools did, kept with its reply (see TurnHandle.note).
        self._notes: dict[str, list[str]] = {}
        self.traces = TraceStore(db, clock)

    # Starting and stopping

    def start(
        self,
        ctx: OwnerContext,
        thread_id: str,
        message: str,
        request_id: str,
        role: str | None = None,
        spoken: bool = False,
        spoken_seconds: float | None = None,
        *,
        rehearsal_expected_revision: int | None = None,
    ) -> dict:
        """Create the turn and start its reply. Must be called on the running event loop.
        A `spoken` turn came from live voice mode, and its reply is read aloud;
        `spoken_seconds` is how long the owner spoke for it."""
        loop = asyncio.get_running_loop()
        text = message.strip()
        if not text or len(text) > MAX_MESSAGE_CHARS:
            raise DomainError("invalid", f"A message needs 1 to {MAX_MESSAGE_CHARS} characters.")
        if role is not None and role not in get_args(ThreadRole):
            raise DomainError("invalid", f"Unknown role: {role}.")
        payload = {"thread_id": thread_id, "text": text, "role": role, "spoken": spoken}
        if rehearsal_expected_revision is not None:
            payload["rehearsal_expected_revision"] = rehearsal_expected_revision
        if spoken_seconds is not None:
            payload["spoken_seconds"] = round(spoken_seconds, 1)
        created = False

        def mutation(conn: sqlite3.Connection) -> dict:
            nonlocal created
            thread = _thread(conn, ctx, thread_id)
            rehearsals = getattr(self, "rehearsals", None)
            if rehearsals is not None:
                rehearsals.guard_start(conn, ctx, thread, role, rehearsal_expected_revision)
            # Interviews keep their own thread: no other role answers in it, and the
            # interviewer answers nowhere else.
            if "interviewer" in (role, thread["role"]) and role not in (None, thread["role"]):
                raise DomainError(
                    "invalid",
                    "An interview thread answers only as the interviewer. Switch to tutoring"
                    " from the interview to change that.",
                )
            if conn.execute(
                "SELECT 1 FROM turns WHERE thread_id = ? AND state = 'running'", (thread_id,)
            ).fetchone():
                raise DomainError(
                    "conflict", "A reply is still running in this thread. Stop it or wait."
                )
            now = self.clock.now().isoformat()
            turn_id, message_id = uuid.uuid4().hex, uuid.uuid4().hex
            conn.execute(
                "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role,"
                " mode, state, study_session_id, user_message_id, spoken, spoken_seconds,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, ?, ?)",
                (
                    turn_id,
                    ctx.owner_id,
                    thread_id,
                    thread["workspace_id"],
                    request_id,
                    role or thread["role"],
                    thread["mode"] if modes.applies(role or thread["role"]) else "chat",
                    session_id,
                    message_id,
                    int(spoken),
                    payload.get("spoken_seconds"),
                    now,
                ),
            )
            user_message = _insert_message(
                conn, ctx, thread_id, turn_id, message_id, "user", text, "complete", None, now
            )
            if rehearsals is not None:
                rehearsals.record_turn(conn, ctx, _turn(conn, ctx, turn_id))
            events.append(conn, ctx.owner_id, turn_id, "accepted", {}, now)
            created = True
            return {
                "turn_id": turn_id,
                "thread_id": thread_id,
                "user_message": user_message,
                "state": "running",
            }

        with self.db.read() as conn:
            thread = dict(_thread(conn, ctx, thread_id))
            replay = conn.execute(
                "SELECT 1 FROM operation_receipts WHERE owner_id = ? AND request_id = ?",
                (ctx.owner_id, request_id),
            ).fetchone()
        workspace_id = thread["workspace_id"]
        if replay is None:
            for check in self.before_turn:
                check(ctx, thread)
        # A new message is foreground activity: it keeps (or opens) the study session.
        session_id = self.study_sessions.current(ctx)
        with self.db.write() as conn:
            result = apply_once(conn, ctx, request_id, "turn.start", payload, mutation, self.clock)
            if result.get("deleted"):
                return result
            state = conn.execute(
                "SELECT state FROM turns WHERE id = ?", (result["turn_id"],)
            ).fetchone()
        result = {**result, "state": state["state"]}
        # A hint for the app to show as a one-tap chip. Nothing switches by itself.
        if modes.applies(role or thread["role"]):
            hints = modes.suggest(text, thread["mode"])
            if hints:
                result["suggest"] = hints
        if created:
            if self.on_turn_start is not None:
                try:
                    self.on_turn_start(ctx, workspace_id)
                except Exception:  # noqa: BLE001 - a hook must not block the reply
                    log.exception("turn start hook failed")
            turn_id = result["turn_id"]
            self._stops[turn_id] = asyncio.Event()
            self._tasks[turn_id] = loop.create_task(self._run(ctx, turn_id))
        return result

    def _recovery_mode(self, conn: sqlite3.Connection, ctx: OwnerContext, turn: sqlite3.Row) -> str:
        """Fail closed for workflows whose lifecycle or tools cannot safely be replayed."""
        thread = _thread(conn, ctx, turn["thread_id"])
        limited = conn.execute(
            "SELECT json_extract(payload_json, '$.limited_by') FROM turn_events"
            " WHERE turn_id = ? AND type = 'completed' ORDER BY seq DESC LIMIT 1",
            (turn["id"],),
        ).fetchone()
        limited_reply = limited is not None and limited[0] in (
            "time",
            "length",
            "rounds",
            "tool_calls",
        )
        if turn["state"] not in ("failed", "stopped") and not (
            turn["state"] == "completed" and limited_reply
        ):
            raise DomainError("conflict", "Only an interrupted reply can be recovered.")
        latest = conn.execute(
            "SELECT id FROM turns WHERE thread_id = ? ORDER BY rowid DESC LIMIT 1",
            (turn["thread_id"],),
        ).fetchone()
        if latest["id"] != turn["id"]:
            raise DomainError("conflict", "Only the latest reply can be recovered.")
        if turn["role"] not in ("study", "tutor", "coach", "mentor", "thinking_partner") or thread[
            "role"
        ] not in ("study", "tutor", "coach", "mentor", "thinking_partner"):
            raise DomainError(
                "conflict", "Recovery is unavailable in this specialized conversation."
            )
        for table in (
            "interview_sessions",
            "dsa_sessions",
            "learn_sessions",
            "practice_sessions",
            "communication_rehearsals",
            "engine_runs",
        ):
            if conn.execute(
                f"SELECT 1 FROM {table} WHERE thread_id = ?", (turn["thread_id"],)
            ).fetchone():
                raise DomainError(
                    "conflict", "Recovery is unavailable in this specialized conversation."
                )
        if conn.execute("SELECT simulation FROM threads WHERE id = ?", (thread["id"],)).fetchone()[
            0
        ]:
            raise DomainError("conflict", "Recovery is unavailable for rehearsals.")
        # Even a running/failed tool event may hide a committed side effect after a crash.
        if (
            conn.execute(
                "SELECT 1 FROM turn_events WHERE turn_id = ? AND type = 'tool_activity'"
                " AND COALESCE(json_extract(payload_json, '$.name'), '') != 'model_fallback'",
                (turn["id"],),
            ).fetchone()
            or conn.execute(
                "SELECT 1 FROM messages WHERE turn_id = ? AND actions_json IS NOT NULL"
                " AND actions_json != '[]'",
                (turn["id"],),
            ).fetchone()
        ):
            raise DomainError(
                "conflict",
                "This reply used tools. Start a new message to avoid repeating saved changes.",
            )
        accepted = conn.execute(
            "SELECT json_extract(payload_json, '$.recovery.mode') FROM turn_events"
            " WHERE turn_id = ? AND type = 'accepted'",
            (turn["id"],),
        ).fetchone()
        continuing = accepted is not None and accepted[0] == "continue"
        return (
            "continue" if continuing or events.received_text(conn, turn["id"]).strip() else "retry"
        )

    def recover(self, ctx: OwnerContext, turn_id: str, request_id: str, mode: str) -> dict:
        """Explicit, receipted attempt using the already accepted user message.

        Recovery is a bounded text-only model call: it never replays the tool loop.
        Its accepted event persists context instructions without a schema migration.
        """
        loop = asyncio.get_running_loop()
        if mode not in ("retry", "continue"):
            raise DomainError("invalid", "Choose retry or continue.")
        created = False
        with self.db.read() as conn:
            source = dict(_turn(conn, ctx, turn_id))
            thread = dict(_thread(conn, ctx, source["thread_id"]))
            replay = conn.execute(
                "SELECT 1 FROM operation_receipts WHERE owner_id = ? AND request_id = ?",
                (ctx.owner_id, request_id),
            ).fetchone()
        if replay is None:
            for check in self.before_turn:
                check(ctx, thread)
        session_id = self.study_sessions.current(ctx)

        def mutation(conn: sqlite3.Connection) -> dict:
            nonlocal created
            original = _turn(conn, ctx, turn_id)
            available = self._recovery_mode(conn, ctx, original)
            if mode != available:
                raise DomainError(
                    "conflict", "Continue a partial reply, or retry a reply with no text."
                )
            now = self.clock.now().isoformat()
            attempt_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role,"
                " mode, state, study_session_id, user_message_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?)",
                (
                    attempt_id,
                    ctx.owner_id,
                    original["thread_id"],
                    original["workspace_id"],
                    request_id,
                    original["role"],
                    original["mode"],
                    session_id,
                    original["user_message_id"],
                    now,
                ),
            )
            events.append(
                conn,
                ctx.owner_id,
                attempt_id,
                "accepted",
                {"recovery": {"source_turn_id": turn_id, "mode": mode}},
                now,
            )
            user = conn.execute(
                "SELECT id, role, text, created_at, turn_id, state, answered_as, actions_json"
                " FROM messages WHERE id = ? AND owner_id = ?",
                (original["user_message_id"], ctx.owner_id),
            ).fetchone()
            created = True
            return {
                "turn_id": attempt_id,
                "thread_id": original["thread_id"],
                "user_message": _message(user),
                "state": "running",
            }

        with self.db.write() as conn:
            result = apply_once(
                conn,
                ctx,
                request_id,
                "turn.recover",
                {"turn_id": turn_id, "mode": mode},
                mutation,
                self.clock,
            )
            state = _turn(conn, ctx, result["turn_id"])["state"]
        if created:
            if self.on_turn_start is not None:
                try:
                    self.on_turn_start(ctx, source["workspace_id"])
                except Exception:  # noqa: BLE001 - a hook must not block the reply
                    log.exception("turn recovery start hook failed")
            self._stops[result["turn_id"]] = asyncio.Event()
            self._tasks[result["turn_id"]] = loop.create_task(self._run(ctx, result["turn_id"]))
        return {**result, "state": state}

    def stop(self, ctx: OwnerContext, turn_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            turn = _turn(conn, ctx, turn_id)
            state = turn["state"]
            if state == "running":
                self._finish(conn, ctx, turn_id, "stopped", {})
                state = "stopped"
            return {"ok": True, "turn_id": turn_id, "state": state}

        with self.db.write() as conn:
            result = apply_once(
                conn, ctx, request_id, "turn.stop", {"turn_id": turn_id}, mutation, self.clock
            )
        if stop := self._stops.get(turn_id):
            stop.set()
        self._notify(turn_id)
        return result

    # Reading

    def events(self, ctx: OwnerContext, turn_id: str, after_seq: int = 0) -> AsyncIterator[dict]:
        """Stored events after `after_seq`, then live ones, ending after the terminal event.

        The turn is checked here, before streaming starts, so a missing turn is a 404.
        """
        with self.db.read() as conn:
            _turn(conn, ctx, turn_id)
        return self._follow(ctx, turn_id, max(after_seq, 0))

    async def _follow(self, ctx: OwnerContext, turn_id: str, after_seq: int) -> AsyncIterator[dict]:
        last = after_seq
        while True:
            # Take the wake-up before reading, so an event written in between is not missed.
            signal = self._signals.setdefault(turn_id, asyncio.Event())
            with self.db.read() as conn:
                state = _turn(conn, ctx, turn_id)["state"]
                rows = events.read_after(conn, ctx.owner_id, turn_id, last)
            for row in rows:
                yield row
                last = row["seq"]
                if row["type"] in events.TERMINAL:
                    return
            if not rows and state != "running":
                return  # the terminal event is at or before after_seq
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(signal.wait(), POLL_SECONDS)

    def messages(self, ctx: OwnerContext, thread_id: str) -> dict:
        with self.db.read() as conn:
            _thread(conn, ctx, thread_id)
            rows = conn.execute(
                "SELECT m.id, m.ordinal, m.role, m.text, m.created_at, m.turn_id, m.state,"
                " m.answered_as, m.actions_json, m.sources_json, t.state AS turn_state,"
                " t.error_json,"
                " CASE WHEN m.role = 'assistant' THEN"
                " json_extract(e.payload_json, '$.limited_by') END AS limited_by"
                " FROM messages m LEFT JOIN turns t ON t.id = m.turn_id AND t.owner_id = m.owner_id"
                " LEFT JOIN turn_events e ON e.turn_id = t.id AND e.owner_id = t.owner_id"
                " AND e.seq = t.last_seq AND e.type = 'completed'"
                " WHERE m.owner_id = ? AND m.thread_id = ? ORDER BY m.ordinal",
                (ctx.owner_id, thread_id),
            ).fetchall()
            running = conn.execute(
                "SELECT id, last_seq FROM turns WHERE owner_id = ? AND thread_id = ?"
                " AND state = 'running'",
                (ctx.owner_id, thread_id),
            ).fetchone()
            items = [_message(row) for row in rows]
            # Old versions omitted empty replies. Project their persisted turn failure as
            # a stable history item without modifying or renumbering the owner's history.
            legacy = conn.execute(
                "SELECT t.*, m.ordinal AS user_ordinal FROM turns t JOIN messages m"
                " ON m.id = t.user_message_id WHERE t.owner_id = ? AND t.thread_id = ?"
                " AND t.state IN ('failed', 'stopped') AND t.assistant_message_id IS NULL",
                (ctx.owner_id, thread_id),
            ).fetchall()
            for turn in legacy:
                item = {
                    "id": turn["id"],
                    "turn_id": turn["id"],
                    "role": "assistant",
                    "text": "",
                    "state": "partial",
                    "answered_as": turn["role"],
                    "created_at": turn["finished_at"] or turn["created_at"],
                    "turn_state": turn["state"],
                    "actions": [],
                    "_position": turn["user_ordinal"] + 0.5,
                }
                if turn["error_json"]:
                    item["error"] = json.loads(turn["error_json"])
                items.append(item)
            items.sort(key=lambda item: item.get("_position", item.get("ordinal", 0)))
            for item in items:
                item.pop("_position", None)
                if item["role"] != "assistant":
                    continue
                try:
                    mode = self._recovery_mode(conn, ctx, _turn(conn, ctx, item["turn_id"]))
                except DomainError:
                    continue
                item["recovery"] = {"turn_id": item["turn_id"], "mode": mode}
        return {
            "items": items,
            "running_turn": (
                {"turn_id": running["id"], "last_seq": running["last_seq"]} if running else None
            ),
        }

    def get_turn(self, ctx: OwnerContext, turn_id: str) -> dict:
        with self.db.read() as conn:
            turn = _turn(conn, ctx, turn_id)
        return {
            "turn_id": turn["id"],
            "thread_id": turn["thread_id"],
            "state": turn["state"],
            "last_seq": turn["last_seq"],
        }

    # Recovery

    def recover_interrupted(self) -> int:
        """Close turns a previous process left running, and settle their open model calls.

        Called once at startup, before any new turn can run. The partial text already
        stored is kept; nothing is sent to a model again.
        """
        with self.db.write() as conn:
            stale = conn.execute(
                "SELECT id, owner_id FROM turns WHERE state = 'running'"
            ).fetchall()
            for row in stale:
                ctx = OwnerContext(owner_id=row["owner_id"], auth_session_id="recovery")
                self._finish(
                    conn,
                    ctx,
                    row["id"],
                    "error",
                    {
                        "code": "interrupted",
                        "message": "The app stopped before this reply finished. "
                        "The text received so far was kept.",
                        "retryable": True,
                    },
                )
            open_calls = conn.execute(
                "SELECT id, owner_id FROM turn_calls WHERE state != 'settled'"
            ).fetchall()
            # A reservation made just before a crash, with no call recorded: never dispatched.
            orphans = conn.execute(
                "SELECT r.id, r.owner_id FROM budget_reservations r"
                " WHERE r.state = 'held' AND r.request_id LIKE 'turn:%'"
                " AND NOT EXISTS (SELECT 1 FROM turn_calls c WHERE c.reservation_id = r.id)"
            ).fetchall()
        for orphan in orphans:
            ctx = OwnerContext(owner_id=orphan["owner_id"], auth_session_id="recovery")
            self.budgets.reconcile(ctx, orphan["id"], UsageOutcome(None, dispatched=False))
        for call in open_calls:
            ctx = OwnerContext(owner_id=call["owner_id"], auth_session_id="recovery")
            self._settle_call(ctx, call["id"], None)
        return len(stale)

    async def aclose(self) -> None:
        """Cancel running reply tasks (shutdown). Their turns are recovered on next start."""
        tasks = [t for t in self._tasks.values() if not t.done()]
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    # The reply task

    async def _run(self, ctx: OwnerContext, turn_id: str) -> None:
        handle = TurnHandle(self, ctx, turn_id)
        try:
            rehearsals = getattr(self, "rehearsals", None)
            if rehearsals is not None and rehearsals.context_block(ctx, handle.thread_id):
                from assistant.mentor.rehearsals import is_stop

                if is_stop(handle.user_text()):
                    handle.text("Rehearsal stopped. You can leave it here.")
                    handle.complete()
                    return
                if care.classify(handle.user_text()):
                    await care_chat(handle)
                    return
                if not is_live(handle.model()) and rehearsals.demo_reply(handle):
                    return
            if handle.recovery:
                await direct_chat(handle)
            else:
                await self.runner(handle)
            if handle.running():
                handle.complete()
        except DomainError as exc:
            handle.fail(exc.code, exc.message, exc.retryable)
        except Exception:
            log.exception("turn %s failed", turn_id)
            handle.fail("internal", "Something went wrong while writing this reply.", True)
        finally:
            self._tasks.pop(turn_id, None)
            self._stops.pop(turn_id, None)
            self._notify(turn_id)

    def _notify(self, turn_id: str) -> None:
        signal = self._signals.pop(turn_id, None)
        if signal is not None:
            signal.set()

    def _finish(
        self, conn: sqlite3.Connection, ctx: OwnerContext, turn_id: str, type_: str, extra: dict
    ) -> bool:
        """Write the one terminal event, keeping any received text as the reply."""
        turn = _turn(conn, ctx, turn_id)
        if turn["state"] != "running":
            return False
        now = self.clock.now().isoformat()
        text = events.received_text(conn, turn_id)
        message_id = None
        notes = self._notes.pop(turn_id, [])
        if text or type_ in ("error", "stopped"):
            message_id = uuid.uuid4().hex
            state = "complete" if type_ == "completed" else "partial"
            _insert_message(
                conn,
                ctx,
                turn["thread_id"],
                turn_id,
                message_id,
                "assistant",
                text,
                state,
                turn["role"],
                now,
            )
            if notes:
                conn.execute(
                    "UPDATE messages SET actions_json = ? WHERE id = ?",
                    (json.dumps(notes, ensure_ascii=False), message_id),
                )
            for hook in self.after_reply:
                hook(conn, ctx, turn, message_id, text)
        conn.execute(
            "UPDATE turns SET state = ?, assistant_message_id = ?, error_json = ?,"
            " finished_at = ? WHERE id = ?",
            (
                events.TERMINAL[type_],
                message_id,
                json.dumps(extra) if type_ == "error" else None,
                now,
                turn_id,
            ),
        )
        payload = {
            **extra,
            "message_id": message_id,
            "text": text,
            "cost": _turn_cost(conn, turn_id),
        }
        events.append(conn, ctx.owner_id, turn_id, type_, payload, now)
        rehearsals = getattr(self, "rehearsals", None)
        if rehearsals is not None:
            rehearsals.record_turn(conn, ctx, _turn(conn, ctx, turn_id))
        return True

    def _settle_call(self, ctx: OwnerContext, call_id: str, failure: dict | None) -> None:
        with self.db.read() as conn:
            call = conn.execute(
                "SELECT reservation_id, state, dispatched, usage_json FROM turn_calls WHERE id = ?",
                (call_id,),
            ).fetchone()
        if call is None or call["state"] == "settled":
            return
        usage = json.loads(call["usage_json"]) if call["usage_json"] else None
        actual = charge_from_usage(usage)
        dispatched = bool(call["dispatched"]) and not (failure or {}).get("not_dispatched")
        if call["reservation_id"] is not None:
            self.budgets.reconcile(
                ctx,
                call["reservation_id"],
                UsageOutcome(actual_microusd=actual, dispatched=dispatched, usage=usage),
            )
        with self.db.write() as conn:
            conn.execute(
                "UPDATE turn_calls SET state = 'settled', charged_microusd = ?, settled_at = ?"
                " WHERE id = ?",
                (
                    actual if dispatched else 0,
                    self.clock.now().isoformat(),
                    call_id,
                ),
            )


# Streamed text is stored in batches at most this far apart, not once per model token. Each
# store is a write transaction; a 44-turn history held 7,698 of them.
TEXT_FLUSH_SECONDS = 0.08


class TurnHandle:
    """What a runner uses to build requests, call models, and report progress."""

    def __init__(self, service: ConversationService, ctx: OwnerContext, turn_id: str) -> None:
        self.service = service
        self.ctx = ctx
        self.turn_id = turn_id
        with service.db.read() as conn:
            turn = _turn(conn, ctx, turn_id)
        self.thread_id: str = turn["thread_id"]
        self.workspace_id: str = turn["workspace_id"]
        self.role: str = turn["role"]
        self.mode: str = turn["mode"]
        self.study_session_id: str | None = turn["study_session_id"]
        self.request_id: str = turn["request_id"]
        self._stop = service._stops.get(turn_id) or asyncio.Event()
        self._layers: tuple[str, str] | None = None
        self.user_message_id: str = turn["user_message_id"]
        self.spoken: bool = bool(turn["spoken"])
        with service.db.read() as conn:
            accepted = conn.execute(
                "SELECT payload_json FROM turn_events WHERE turn_id = ? AND type = 'accepted'",
                (turn_id,),
            ).fetchone()
        self.recovery = json.loads(accepted["payload_json"]).get("recovery") if accepted else None
        self._pending: list[str] = []
        self._flushed = 0.0
        self._timer: asyncio.TimerHandle | None = None

    # State

    def running(self) -> bool:
        with self.service.db.read() as conn:
            return _turn(conn, self.ctx, self.turn_id)["state"] == "running"

    @property
    def stop_requested(self) -> asyncio.Event:
        return self._stop

    def model(self, tier: str = "conversation") -> ModelPort:
        model = model_for(self.service.models, tier)
        if model is None:
            raise DomainError("model_not_configured", f"No {tier} model is configured.")
        return model

    # Events

    def _emit(self, type_: str, payload: dict) -> bool:
        # Text held back goes first, so events stay in the order they happened.
        if type_ != "text_delta" and not self.flush():
            return False
        return self._store(type_, payload)

    def _store(self, type_: str, payload: dict) -> bool:
        service = self.service
        with service.db.write() as conn:
            if _turn(conn, self.ctx, self.turn_id)["state"] != "running":
                return False
            events.append(
                conn,
                self.ctx.owner_id,
                self.turn_id,
                type_,
                payload,
                service.clock.now().isoformat(),
            )
            if type_ == "text_delta" and payload.get("text"):
                # Uninstrumented tutor prose may contain an answer. Record that uncertainty
                # before streaming it, including partial replies that are stopped later.
                from assistant.learning.activities import record_tutor_output

                record_tutor_output(conn, self.ctx, self.thread_id, service.clock)
        service._notify(self.turn_id)
        return True

    def text(self, delta: str) -> bool:
        """Store a text delta, batched: True while the turn is running as far as is known,
        False when it already ended (the text is dropped). A delta waits at most
        TEXT_FLUSH_SECONDS, and always goes out before any other event."""
        if not delta:
            return False
        self._pending.append(delta)
        if time.monotonic() - self._flushed >= TEXT_FLUSH_SECONDS:
            return self.flush()
        if self._timer is None:
            try:
                self._timer = asyncio.get_running_loop().call_later(
                    TEXT_FLUSH_SECONDS, self._tick
                )
            except RuntimeError:  # no running loop: store at once
                return self.flush()
        return True

    def _tick(self) -> None:
        self._timer = None
        try:
            self.flush()
        except Exception:
            log.exception("storing streamed text failed")

    def flush(self) -> bool:
        """Store the text held back. False when the turn already ended."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if not self._pending:
            return True
        text = "".join(self._pending)
        self._pending.clear()
        self._flushed = time.monotonic()
        return self._store("text_delta", {"text": text})

    def note(self, text: str) -> None:
        """Keep a line about what a tool did; it is stored with the reply and sent back with
        the history, so a later turn knows what this one did (agent quality review)."""
        self.service._notes.setdefault(self.turn_id, []).append(text)

    def tool_activity(self, call_id: str, name: str, summary: str, state: str) -> bool:
        return self._emit(
            "tool_activity", {"call_id": call_id, "name": name, "summary": summary, "state": state}
        )

    def complete(self, limited_by: str | None = None) -> bool:
        return self._terminal("completed", {"limited_by": limited_by} if limited_by else {})

    def fail(self, code: str, message: str, retryable: bool = False) -> bool:
        return self._terminal("error", {"code": code, "message": message, "retryable": retryable})

    def _terminal(self, type_: str, extra: dict) -> bool:
        service = self.service
        self.flush()
        with service.db.write() as conn:
            done = service._finish(conn, self.ctx, self.turn_id, type_, extra)
        service._notify(self.turn_id)
        return done

    # Requests

    def user_text(self) -> str:
        """The owner's message that started this turn."""
        with self.service.db.read() as conn:
            row = conn.execute(
                "SELECT text FROM messages WHERE id = ?", (self.user_message_id,)
            ).fetchone()
        return row["text"] if row else ""

    def history(self) -> list[ModelMessage]:
        with self.service.db.read() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE owner_id = ? AND thread_id = ?",
                (self.ctx.owner_id, self.thread_id),
            ).fetchone()[0]
            rows = conn.execute(
                "SELECT id, role, text, actions_json FROM messages WHERE owner_id = ?"
                " AND thread_id = ? ORDER BY ordinal LIMIT -1 OFFSET ?",
                (self.ctx.owner_id, self.thread_id, history_start(total)),
            ).fetchall()
        messages: list[ModelMessage] = []
        if self.recovery and not any(row["id"] == self.user_message_id for row in rows):
            # A chain may fill the bounded history with assistant segments. Pin its
            # accepted request so trimming cannot erase both intent and partial context.
            messages.append(ModelMessage.text("user", self.user_text()))
        for row in rows:
            text = row["text"]
            if not text and not row["actions_json"]:
                continue  # Empty failed replies are history notices, not provider content.
            if row["actions_json"]:
                # The app's record of what the reply's tools did, ahead of what it said.
                done = "; ".join(json.loads(row["actions_json"]))
                text = f"[Tools used in this reply: {done}]\n\n{text}"
            # Providers want alternating roles; a failed turn can leave two user messages.
            if messages and messages[-1].role == row["role"]:
                merged = messages[-1].plain_text() + "\n\n" + text
                messages[-1] = ModelMessage.text(row["role"], merged)
            else:
                messages.append(ModelMessage.text(row["role"], text))
        if self.recovery:
            messages.append(
                ModelMessage.text(
                    "user",
                    "Continue the interrupted reply from where it stopped. Do not repeat the text"
                    " already provided. Answer with text only; do not perform any actions."
                    if self.recovery["mode"] == "continue"
                    else "Retry the reply to my last request. Answer with text only; "
                    "do not perform any actions.",
                )
            )
        # The history must start with the owner speaking.
        while messages and messages[0].role != "user":
            messages.pop(0)
        return messages

    async def prepare(self) -> None:
        """Pack the turn's context off the event loop. Packing reads the database and asks the
        embedding model for the message's vector, and a slow Ollama must not hold up every
        other request while it answers. build_request then finds the layers ready."""
        if self._layers is None:
            service = self.service
            self._layers = await asyncio.to_thread(
                service.context_layers,
                self.ctx,
                self.workspace_id,
                self.thread_id,
                self.role,
                self.user_text(),
            )

    def build_request(
        self,
        *,
        tier: str = "conversation",
        tools: list[ToolDefinition] | None = None,
        server_tools: list[str] | None = None,
        messages: list[ModelMessage] | None = None,
        max_output_tokens: int | None = None,
        tool_choice: str = "auto",
        extra_volatile: tuple[str, ...] = (),
        server_tool_uses: dict[str, int] | None = None,
    ) -> ModelRequest:
        service = self.service
        settings = service.settings.get(self.ctx)
        local_now = service.clock.now().astimezone(ZoneInfo(settings["timezone"]))
        if self._layers is None:
            # Packed once per turn, so every round of the turn sends the same prefix.
            self._layers = service.context_layers(
                self.ctx, self.workspace_id, self.thread_id, self.role, self.user_text()
            )
        slow, volatile = self._layers
        rehearsals = getattr(service, "rehearsals", None)
        simulation = rehearsals.context_block(self.ctx, self.thread_id) if rehearsals else ""
        policy = for_role(self.role, settings, self.mode)
        if simulation:
            tools, server_tools, server_tool_uses = [], [], {}
        if max_output_tokens is None:
            max_output_tokens = reply_tokens(policy, settings)
        system = (
            [SystemBlock(simulation, "slow", cache=True)]
            if simulation
            else list(policy.system_blocks)
        )
        if slow:
            system.append(SystemBlock(slow, "slow", cache=True))
        system.append(SystemBlock(volatile_text(local_now), "volatile"))
        if volatile:
            system.append(SystemBlock(volatile, "volatile"))
        if self.spoken:
            mode = VoiceSettings(service.db, service.clock).get(self.ctx).get("live_mode", "rich")
            system.append(SystemBlock(spoken_text(self.role, mode), "volatile"))
        system += [SystemBlock(text, "volatile") for text in extra_volatile]
        return ModelRequest(
            system=system,
            messages=messages if messages is not None else self.history(),
            tools=tools or [],
            server_tools=server_tools or [],
            server_tool_uses=server_tool_uses or {},
            tool_choice=tool_choice,
            max_output_tokens=max_output_tokens,
            tier=tier,
            role=self.role,
            attribution={
                "owner_id": self.ctx.owner_id,
                "workspace_id": self.workspace_id,
                "thread_id": self.thread_id,
                "turn_id": self.turn_id,
                "study_session_id": self.study_session_id,
            },
        )

    # Model calls

    async def call(
        self,
        model: ModelPort,
        request: ModelRequest,
        round_no: int,
        *,
        deadline: float | None = None,
        web_searches: int | None = None,
        on_tool_call: Callable[[dict], None] | None = None,
    ) -> CallResult:
        """One model call: admit, dispatch, stream into the turn, settle.

        `deadline` is a loop time; when it passes the stream is closed and the result is
        marked timed out. A stop closes the stream after a short grace for late usage.
        Text from the model is stored as it arrives, unless the turn has ended.
        """
        call_id = self._admit(model, request, round_no, web_searches)
        result = CallResult()
        if self._stop.is_set() or not self.running():
            result.stopped = True
            self.service._settle_call(self.ctx, call_id, None)
            return result

        started = time.monotonic()
        first_token: list[float] = []

        async def consume() -> None:
            async with contextlib.aclosing(model.stream(request)) as stream:
                async for event in stream:
                    if event.type == "text_delta":
                        if not first_token:
                            first_token.append(time.monotonic() - started)
                        if self.text(event.payload.get("text", "")):
                            result.text += event.payload["text"]
                    elif event.type == "tool_call":
                        result.tool_calls.append(event.payload)
                        if on_tool_call is not None:
                            on_tool_call(event.payload)
                    elif event.type == "usage":
                        result.usage = event.payload
                        self._record_usage(call_id, event.payload)
                    elif event.type == "completed":
                        result.stop_reason = event.payload.get("stop_reason") or "end_turn"
                        result.content = event.payload.get("content")
                    elif event.type == "failed":
                        result.failure = event.payload

        with self.service.db.write() as conn:
            conn.execute(
                "UPDATE turn_calls SET state = 'dispatched', dispatched = 1 WHERE id = ?",
                (call_id,),
            )
        loop = asyncio.get_running_loop()
        consumer = asyncio.create_task(consume())
        stopper = asyncio.create_task(self._stop.wait())
        try:
            timeout = None if deadline is None else max(deadline - loop.time(), 0)
            done, _ = await asyncio.wait(
                {consumer, stopper}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
            )
            if consumer not in done:
                if stopper in done:
                    result.stopped = True
                    # Text is no longer stored (the turn has ended), but usage still is.
                    await asyncio.wait({consumer}, timeout=STOP_GRACE_SECONDS)
                else:
                    result.timed_out = True
            if not consumer.done():
                consumer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await consumer
        except Exception as exc:
            log.exception("model call failed in turn %s", self.turn_id)
            result.failure = {
                "code": "provider_error",
                "message": "The model stream failed.",
                "retryable": True,
                "detail": type(exc).__name__,
            }
        finally:
            stopper.cancel()
            consumer.cancel()
            self.service.traces.record(
                owner_id=self.ctx.owner_id,
                turn_id=self.turn_id,
                call_id=call_id,
                round_no=round_no,
                model=model.model,
                request=request,
                reply={
                    "text": result.text,
                    "tool_calls": result.tool_calls,
                    "stop_reason": result.stop_reason,
                    "failure": result.failure,
                    "stopped": result.stopped,
                    "timed_out": result.timed_out,
                    "usage": result.usage,
                    "first_token_ms": round(first_token[0] * 1000) if first_token else None,
                    "total_ms": round((time.monotonic() - started) * 1000),
                },
            )
            self.service._settle_call(self.ctx, call_id, result.failure)
        if self._stop.is_set():
            result.stopped = True
        return result

    def _admit(
        self, model: ModelPort, request: ModelRequest, round_no: int, searches: int | None
    ) -> str:
        service = self.service
        reservation_id = None
        if model.capabilities.paid:
            if self.study_session_id is None:
                raise DomainError("not_found", "This turn has no study session.")
            bound = upper_bound_microusd(model.model, request, web_searches=searches)
            reservation = service.budgets.reserve(
                self.ctx,
                self.study_session_id,
                bound,
                request_id=f"turn:{self.turn_id}:{round_no}",
                purpose=f"turn:{request.tier}",
            )
            reservation_id = reservation.id
        call_id = uuid.uuid4().hex
        with service.db.write() as conn:
            conn.execute(
                "INSERT INTO turn_calls (id, owner_id, turn_id, round, model, reservation_id,"
                " state, created_at) VALUES (?, ?, ?, ?, ?, ?, 'reserved', ?)",
                (
                    call_id,
                    self.ctx.owner_id,
                    self.turn_id,
                    round_no,
                    model.model,
                    reservation_id,
                    service.clock.now().isoformat(),
                ),
            )
        return call_id

    def _record_usage(self, call_id: str, usage: dict) -> None:
        with self.service.db.write() as conn:
            conn.execute(
                "UPDATE turn_calls SET usage_json = ? WHERE id = ? AND state != 'settled'",
                (json.dumps(usage), call_id),
            )


async def direct_chat(handle: TurnHandle) -> None:
    """The Task 6 runner: one model call, no tools."""
    if care.classify(handle.user_text()):
        await care_chat(handle)
        return
    model = handle.model("conversation")
    await handle.prepare()
    result = await handle.call(model, handle.build_request(), 0)
    if result.stopped:
        return
    if result.failure:
        failure = result.failure
        handle.fail(
            failure.get("code", "provider_error"),
            failure.get("message", "The model failed."),
            bool(failure.get("retryable")),
        )
    elif result.timed_out:
        handle.fail("timeout", "The reply took too long. The text so far was kept.", True)
    elif result.stop_reason == "max_tokens":
        handle.complete(limited_by="length")
    else:
        handle.complete()


async def care_chat(handle: TurnHandle) -> None:
    """The care path: one call with the care instructions and no tools.

    The owner always gets a caring answer. When no model can give one (demo mode, a budget
    refusal, a failure or timeout), CARE_REPLY is written instead, or after any partial text.
    """
    model = handle.model("conversation")
    result = None
    if is_live(model):
        try:
            await handle.prepare()
            request = handle.build_request(extra_volatile=(prompt("care"),))
            result = await handle.call(model, request, 0)
        except DomainError:
            log.warning("care reply fell back for turn %s", handle.turn_id, exc_info=True)
        if result is not None and result.stopped:
            return
    if result is None or result.failure or result.timed_out or not result.text.strip():
        partial = result is not None and result.text.strip()
        handle.text(f"\n\n{care.CARE_REPLY}" if partial else care.CARE_REPLY)
    handle.complete()


def _message(row: sqlite3.Row) -> dict:
    hidden = {"actions_json", "error_json", "sources_json"}
    item = {key: row[key] for key in row.keys() if key not in hidden}
    if "error_json" in row.keys() and row["error_json"] and row["role"] == "assistant":
        item["error"] = json.loads(row["error_json"])
    # What the reply's tools changed (set a reminder, proposed a memory), one line each.
    item["actions"] = json.loads(row["actions_json"]) if row["actions_json"] else []
    # The places of their material the reply cited, numbered as in its text.
    if "sources_json" in row.keys() and row["sources_json"]:
        item["sources"] = json.loads(row["sources_json"])
    return item


def _thread(conn: sqlite3.Connection, ctx: OwnerContext, thread_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT t.id, t.workspace_id, t.role, t.mode FROM threads t"
        " JOIN workspaces w ON w.id = t.workspace_id"
        " WHERE t.id = ? AND t.owner_id = ? AND w.archived_at IS NULL",
        (thread_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That thread was not found.")
    return row


def _turn(conn: sqlite3.Connection, ctx: OwnerContext, turn_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM turns WHERE id = ? AND owner_id = ?", (turn_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That turn was not found.")
    return row


def _insert_message(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    thread_id: str,
    turn_id: str,
    message_id: str,
    role: str,
    text: str,
    state: str,
    answered_as: str | None,
    at: str,
) -> dict:
    ordinal = conn.execute(
        "SELECT COALESCE(MAX(ordinal), 0) + 1 FROM messages WHERE thread_id = ?", (thread_id,)
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text, state,"
        " answered_as, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (message_id, ctx.owner_id, thread_id, turn_id, ordinal, role, text, state, answered_as, at),
    )
    return {
        "id": message_id,
        "role": role,
        "text": text,
        "created_at": at,
        "turn_id": turn_id,
        "state": state,
        "answered_as": answered_as,
    }


def _turn_cost(conn: sqlite3.Connection, turn_id: str) -> dict:
    """What the turn's model calls cost so far, as the client shows it."""
    calls = conn.execute(
        "SELECT reservation_id, state, charged_microusd FROM turn_calls WHERE turn_id = ?",
        (turn_id,),
    ).fetchall()
    paid = [c for c in calls if c["reservation_id"] is not None]
    if not paid:
        return {"status": "demo", "microusd": 0}
    if any(c["state"] != "settled" or c["charged_microusd"] is None for c in paid):
        return {"status": "unknown", "microusd": None}
    return {"status": "exact", "microusd": sum(c["charged_microusd"] for c in paid)}
