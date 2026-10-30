"""Everyday tools and the owner's day: what makes the assistant useful beyond one subject.

Added with the agent quality review (2026-10-23). The assistant could explain and propose,
but could not see the owner's day, set a reminder they asked for, run their recall
questions, look back at earlier conversations, keep a reflection or a decision, or offer to
remember something. These tools close that gap; `today_snapshot` also feeds the context
packer, so the model knows the day without having to ask.

Scope follows the existing privacy rule: personal (Me) records reach a turn only in the
owner's personal space (or when they allowed personal records in learning contexts). A
learning workspace sees its own work and nothing from Me.

Consent follows the existing rule too, with one addition the owner chose (decisions D2 and
D4 of the review): a reminder the owner explicitly asks for is set directly, and a plain
yes in chat can accept a suggestion or memory the assistant proposed. Marking work done,
deleting, and editing the owner's own notes stay explicit owner actions.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.agent.tools import Tool, ToolCall
from assistant.continuity.profile import ProfileProposal
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.retrieval import embeddings

MAX_LISTED = 8
SNIPPET_CHARS = 300
REMINDER_HORIZON = timedelta(hours=24)
# Words too common to search conversations by.
_COMMON = frozenset(
    "a an and are as at be but by can could did do does for from had has have how i if in"
    " is it its me my of on or our so that the their them then there these this to us was we"
    " were what when where which who why will with would you your about again last week we"
    " said decide decided talk talked discussed".split()
)


# About me fields the mentor may learn in conversation, in the order worth asking about.
ABOUT_ME_FIELDS = (
    "goals",
    "work_hours",
    "routine",
    "weekly_availability",
    "work_location",
    "motivators",
    "avoid_topics",
)


def personal_scope(services, ctx: OwnerContext, workspace_id: str, role: str | None) -> bool:
    """Whether a turn may see personal (Me) records: the mentor in the personal space, or
    any role when the owner allowed personal records in learning contexts."""
    continuity = getattr(services, "continuity", None)
    allowed = False
    if continuity is not None:
        from assistant.continuity.memory import read_settings

        with services.workspaces.db.read() as conn:
            allowed = read_settings(conn, ctx)["personal_in_learning"]
    if allowed:
        return True
    return role == "mentor" and services.workspaces.is_personal(ctx, workspace_id)


def _zone(conn: sqlite3.Connection, ctx: OwnerContext) -> ZoneInfo:
    row = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
    return ZoneInfo(row["timezone"])


def _local(value: str | None, zone: ZoneInfo) -> str | None:
    if not value:
        return None
    return datetime.fromisoformat(value).astimezone(zone).strftime("%a %d %b, %H:%M")


def today_snapshot(services, ctx: OwnerContext, workspace_id: str, personal: bool) -> dict:
    """The owner's day as this turn may see it. Read-only; nothing is generated here."""
    db = services.workspaces.db
    now = services.workspaces.clock.now()
    with db.read() as conn:
        zone = _zone(conn, ctx)
        local_now = now.astimezone(zone)
        today = local_now.date().isoformat()
        personal_ids = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM workspaces WHERE owner_id = ? AND personal = 1", (ctx.owner_id,)
            )
        ]
        spaces = sorted({workspace_id, *(personal_ids if personal else [])})
        marks = ",".join("?" * len(spaces))
        plan = []
        row = conn.execute(
            "SELECT r.items_json FROM daily_plans p JOIN daily_plan_revisions r"
            " ON r.plan_id = p.id AND r.revision = p.revision"
            " WHERE p.owner_id = ? AND p.workspace_id = ? AND p.local_date = ?",
            (ctx.owner_id, workspace_id, today),
        ).fetchone()
        if row is not None:
            for item in json.loads(row["items_json"]):
                if item.get("action_id"):
                    action = conn.execute(
                        "SELECT title, state FROM actions WHERE id = ?", (item["action_id"],)
                    ).fetchone()
                    if action is not None:
                        plan.append(
                            {
                                "slot": item["slot"],
                                "title": action["title"],
                                "minutes": item["minutes"],
                                "state": action["state"],
                            }
                        )
                elif item.get("slot") == "review":
                    plan.append(
                        {
                            "slot": "review",
                            "title": f"{len(item.get('recall_ids', []))} recall questions",
                            "minutes": item["minutes"],
                            "state": "planned",
                        }
                    )
        open_work = [
            {
                "id": r["id"],
                "kind": r["kind"],
                "title": r["title"],
                "minutes": r["minutes"],
                "state": r["state"],
                "due": _local(r["due_at"], zone),
                "planned_on": r["planned_on"],
            }
            for r in conn.execute(
                f"SELECT * FROM actions WHERE owner_id = ? AND workspace_id IN ({marks})"
                " AND state IN ('accepted', 'in_progress')"
                " ORDER BY due_at IS NULL, due_at, planned_on IS NULL, planned_on, created_at"
                f" LIMIT {MAX_LISTED}",
                (ctx.owner_id, *spaces),
            )
        ]
        waiting = [
            {"kind": "action", "id": r["id"], "title": r["title"], "minutes": r["minutes"]}
            for r in conn.execute(
                f"SELECT id, title, minutes FROM actions WHERE owner_id = ?"
                f" AND workspace_id IN ({marks}) AND state = 'suggested'"
                f" ORDER BY created_at DESC LIMIT {MAX_LISTED}",
                (ctx.owner_id, *spaces),
            )
        ]
        waiting += [
            {"kind": "memory", "id": r["id"], "title": r["text"]}
            for r in conn.execute(
                "SELECT id, text FROM memory_proposals WHERE owner_id = ? AND state = 'proposed'"
                " AND (personal = 0 OR ?) ORDER BY created_at DESC LIMIT 5",
                (ctx.owner_id, int(personal)),
            )
        ]
        recall_due = conn.execute(
            "SELECT COUNT(*) FROM recall_items WHERE owner_id = ? AND workspace_id = ?"
            " AND state = 'active' AND due_on <= ?",
            (ctx.owner_id, workspace_id, today),
        ).fetchone()[0]
        reminders = [
            {"title": r["title"], "at": _local(r["due_at"], zone)}
            for r in conn.execute(
                "SELECT title, due_at, workspace_id FROM reminders WHERE owner_id = ?"
                " AND state IN ('scheduled', 'snoozed') AND due_at >= ? AND due_at <= ?"
                " AND (workspace_id = ? OR (? AND (workspace_id IS NULL"
                f" OR workspace_id IN ({','.join('?' * len(personal_ids)) or 'NULL'}))))"
                f" ORDER BY due_at LIMIT {MAX_LISTED}",
                (
                    ctx.owner_id,
                    stamp(now),
                    stamp(now + REMINDER_HORIZON),
                    workspace_id,
                    int(personal),
                    *personal_ids,
                ),
            )
        ]
        snapshot = {
            "now": local_now.strftime("%A %d %B, %H:%M"),
            "plan": plan,
            "open_work": open_work,
            "waiting_for_ok": waiting,
            "recall_due": recall_due,
            "reminders_next_24h": reminders,
        }
        if personal:
            snapshot["practices_today"] = [
                {"text": r["text"], "minutes": r["minutes"], "state": r["state"]}
                for r in conn.execute(
                    "SELECT text, minutes, state FROM mentor_suggestions WHERE owner_id = ?"
                    " AND local_date = ? ORDER BY created_at",
                    (ctx.owner_id, today),
                )
            ]
            snapshot["reported_today"] = [
                {"kind": r["kind"], "note": r["note"]}
                for r in conn.execute(
                    "SELECT kind, note FROM wellbeing_signals WHERE owner_id = ?"
                    " AND local_date = ? ORDER BY created_at",
                    (ctx.owner_id, today),
                )
            ]
            # Getting to know them happens in this conversation, not a separate form.
            row = conn.execute(
                "SELECT data_json FROM profiles WHERE owner_id = ?", (ctx.owner_id,)
            ).fetchone()
            about = json.loads(row["data_json"]) if row else {}
            pending = {
                r["field"]: r["id"]
                for r in conn.execute(
                    "SELECT id, field FROM profile_proposals WHERE owner_id = ?"
                    " AND state = 'proposed' ORDER BY created_at",
                    (ctx.owner_id,),
                )
            }
            snapshot["about_me_gaps"] = [
                f for f in ABOUT_ME_FIELDS if not about.get(f) and f not in pending
            ]
            snapshot["waiting_for_ok"] += [
                {"kind": "about_me", "id": proposal_id, "title": f"About me: {field}"}
                for field, proposal_id in pending.items()
            ]
    return snapshot


def render_today(snapshot: dict) -> str:
    """The snapshot as a short context block; empty parts are left out."""
    lines = [f"Today ({snapshot['now']}):"]
    if snapshot["plan"]:
        lines.append(
            "- Today's plan: "
            + "; ".join(
                f"{p['title']} ({p['minutes']} min, {p['state']})" for p in snapshot["plan"]
            )
        )
    if snapshot["open_work"]:
        parts = []
        for w in snapshot["open_work"]:
            when = f", due {w['due']}" if w["due"] else ""
            when = when or (f", planned {w['planned_on']}" if w["planned_on"] else "")
            parts.append(f"{w['title']} ({w['kind']}{when})")
        lines.append("- Open work they accepted: " + "; ".join(parts))
    if snapshot["waiting_for_ok"]:
        lines.append(
            "- Waiting for their OK (accept_suggestion takes kind and id): "
            + "; ".join(f"{w['kind']} {w['id']}: {w['title']}" for w in snapshot["waiting_for_ok"])
        )
    if snapshot["reminders_next_24h"]:
        lines.append(
            "- Reminders in the next 24 hours: "
            + "; ".join(f"{r['title']} at {r['at']}" for r in snapshot["reminders_next_24h"])
        )
    if snapshot.get("practices_today"):
        lines.append(
            "- Practices suggested today: "
            + "; ".join(
                f"{p['text']} ({p['minutes']} min, {p['state']})"
                for p in snapshot["practices_today"]
            )
        )
    if snapshot.get("about_me_gaps"):
        lines.append(
            "- About me has nothing yet on: "
            + ", ".join(f.replace("_", " ") for f in snapshot["about_me_gaps"])
            + ". When it fits what you are talking about, ask about one of these (never a"
            " questionnaire) and propose what they tell you with propose_about_me."
        )
    if snapshot.get("reported_today"):
        lines.append(
            "- They reported today (adapt to it; never push through it): "
            + "; ".join(
                r["kind"] + (f" ({r['note']})" if r["note"] else "")
                for r in snapshot["reported_today"]
            )
        )
    return "\n".join(lines) if len(lines) > 1 else ""


def _when(day: str, at: str, zone: ZoneInfo, now: datetime) -> datetime:
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        raise DomainError("invalid", "The time must look like 07:30 (24-hour clock).")
    local_today = now.astimezone(zone).date()
    if day == "today":
        when_day = local_today
    elif day == "tomorrow":
        when_day = local_today + timedelta(days=1)
    else:
        try:
            when_day = date.fromisoformat(day)
        except ValueError:
            raise DomainError("invalid", "The day must be today, tomorrow or YYYY-MM-DD.") from None
    hour, minute = (int(part) for part in at.split(":"))
    when = datetime.combine(when_day, time(hour, minute), zone)
    if when <= now:
        raise DomainError(
            "in_the_past",
            "That time has already passed. Ask whether they meant tomorrow or another day.",
        )
    if when > now + timedelta(days=366):
        raise DomainError("invalid", "Choose a time within the next year.")
    return when


def everyday_tools(services) -> list[Tool]:
    """The tools. Services are looked up when a tool runs, so tools can be registered
    before every service exists (app.py builds the registry part-way through)."""
    from assistant.coaching.models import ActionDraft

    def personal(call: ToolCall) -> bool:
        return personal_scope(services, call.ctx, call.workspace_id, call.role)

    def today(call: ToolCall, arguments: dict) -> dict:
        return today_snapshot(services, call.ctx, call.workspace_id, personal(call))

    def set_reminder(call: ToolCall, arguments: dict) -> dict:
        with services.workspaces.db.read() as conn:
            zone = _zone(conn, call.ctx)
        now = services.workspaces.clock.now()
        when = _when(arguments.get("day", "today"), arguments["time"], zone, now)
        action = services.coaching.create_on_request(
            call.ctx,
            call.workspace_id,
            ActionDraft(
                kind="todo",
                goal_id=None,
                title=arguments["title"],
                reason="You asked for this reminder in a conversation.",
                minutes=0,
                finish_condition="",
                smaller_version=None,
                origin_message_id=call.message_id,
                due_at=when,
            ),
            call.request_id,
        )
        settings = services.reminders.settings(call.ctx) if hasattr(services, "reminders") else {}
        out = {"id": action["id"], "title": action["title"], "at": when.strftime("%a %d %b, %H:%M")}
        quiet = settings.get("quiet_start"), settings.get("quiet_end")
        if all(quiet) and _in_quiet(when.time(), *quiet):
            out["note"] = (
                f"That is inside quiet hours ({quiet[0]} to {quiet[1]}), so it will arrive when"
                " quiet hours end. Mention this."
            )
        return out

    def quiz_me(call: ToolCall, arguments: dict) -> dict:
        items = services.recall.due(call.ctx, call.workspace_id, limit=arguments.get("limit", 5))
        return {
            "due": [
                {"id": i.id, "question": i.question, "answer_hint": i.answer_hint, "why": i.why}
                for i in items
            ],
            "how": "Ask one question at a time and let them answer before you check it against"
            " answer_hint (never show the hint first). Record each with recall_result.",
        }

    def recall_result(call: ToolCall, arguments: dict) -> dict:
        item = services.recall.get(call.ctx, arguments["item_id"])
        if item.workspace_id != call.workspace_id:
            raise DomainError("not_found", "That recall question is not in this workspace.")
        done = services.recall.record_result(
            call.ctx,
            arguments["item_id"],
            None,
            call.request_id,
            result=arguments["result"],
            hints=arguments.get("hints", 0),
        )
        return {"id": done.id, "next_due": done.due_on}

    def search_conversations(call: ToolCall, arguments: dict) -> dict:
        return {
            "hits": find_in_conversations(
                services, call.ctx, arguments["query"], personal(call), call.thread_id
            )
        }

    def save_decision(call: ToolCall, arguments: dict) -> dict:
        made = services.decisions.create(
            call.ctx,
            call.workspace_id,
            call.request_id,
            question=arguments["question"],
            assumptions=arguments.get("assumptions", []),
            options=arguments["options"],
            chosen=arguments["chosen"],
            experiment=arguments.get("experiment", ""),
            expected=arguments.get("expected", ""),
            review_on=arguments.get("review_on"),
            thread_id=call.thread_id,
        )
        return {"id": made["id"], "review_on": made.get("review_on")}

    def save_reflection(call: ToolCall, arguments: dict) -> dict:
        if not personal(call):
            raise DomainError("not_here", "Reflections are kept only in the Me space.")
        made = services.mentor.reflect(
            call.ctx, arguments["text"], call.request_id, arguments.get("next_step")
        )
        return {"id": made.id}

    def propose_memory(call: ToolCall, arguments: dict) -> dict:
        is_personal = personal(call) and call.role == "mentor"
        made = services.memory.propose(
            call.ctx,
            arguments["kind"],
            arguments["text"],
            call.request_id,
            workspace_id=call.workspace_id if arguments.get("scope") == "this_workspace" else None,
            personal=is_personal,
            thread_id=call.thread_id,
            message_id=call.message_id,
        )
        return made | {"note": "It is remembered once they confirm it."}

    def propose_about_me(call: ToolCall, arguments: dict) -> dict:
        if not (personal(call) and call.role == "mentor"):
            raise DomainError("not_here", "About me is filled in from Me.")
        raw = arguments["value"]
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            value = raw
        made = services.profiles.propose(
            call.ctx,
            ProfileProposal(arguments["field"], value, arguments["reason"], call.message_id),
            call.request_id,
        )
        return {
            "id": made["id"],
            "field": made["field"],
            "state": "proposed",
            "note": "It goes into About me once they confirm it.",
        }

    def accept_suggestion(call: ToolCall, arguments: dict) -> dict:
        if arguments["kind"] == "about_me":
            if not personal(call):
                raise DomainError("not_found", "That proposal was not found here.")
            revision = services.profiles.view(call.ctx)["profile"]["revision"]
            services.profiles.accept(call.ctx, arguments["id"], revision, call.request_id)
            return {"id": arguments["id"], "state": "accepted"}
        if arguments["kind"] == "memory":
            proposal = services.memory._proposal(call.ctx, arguments["id"])
            if proposal["personal"] and not personal(call):
                raise DomainError("not_found", "That proposal was not found here.")
            record = services.memory.accept_proposal(call.ctx, arguments["id"], call.request_id)
            return {"remembered": record["text"]}
        action = services.coaching.get_action(call.ctx, arguments["id"])
        allowed = {call.workspace_id}
        if personal(call):
            allowed |= set(_personal_ids(services, call.ctx))
        if action["workspace_id"] not in allowed:
            raise DomainError("not_found", "That suggestion was not found here.")
        if action["state"] != "suggested":
            return {"id": action["id"], "state": action["state"], "note": "Already decided."}
        done = services.coaching.transition(
            call.ctx, action["id"], "accepted", action["revision"], call.request_id
        )
        return {"id": done["id"], "title": done["title"], "state": done["state"]}

    text = {"type": "string", "minLength": 1, "maxLength": 500}
    items = {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 300}}
    return [
        Tool(
            name="today",
            description=(
                "The owner's day as this conversation may see it: today's plan, open work,"
                " suggestions waiting for their OK, due recall questions, reminders in the"
                " next 24 hours, and (in Me) today's practices and how they said they feel."
            ),
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=today,
            summary=lambda _: "Looked at your day",
        ),
        Tool(
            name="set_reminder",
            description=(
                "Set a reminder the owner asked for, at a day and time in their time zone. It"
                " becomes a to-do with that due time and is delivered like other reminders"
                " (quiet hours and the daily cap still apply). Only when they asked for one."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1, "maxLength": 200},
                    "day": {
                        "type": "string",
                        "minLength": 5,
                        "maxLength": 10,
                        "description": "today, tomorrow, or YYYY-MM-DD",
                    },
                    "time": {
                        "type": "string",
                        "minLength": 5,
                        "maxLength": 5,
                        "description": "24-hour HH:MM",
                    },
                },
                "required": ["title", "time"],
                "additionalProperties": False,
            },
            handler=set_reminder,
            effect="write",
            summary=lambda a: f"Set a reminder: {a.get('title', '')}"[:120],
        ),
        Tool(
            name="quiz_me",
            description="The owner's recall questions due in this workspace, to quiz them.",
            input_schema={
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 10}},
                "additionalProperties": False,
            },
            handler=quiz_me,
            summary=lambda _: "Picked your due recall questions",
        ),
        Tool(
            name="recall_result",
            description=(
                "Record how the owner did on one recall question you asked: right, partly or"
                " wrong, and how many hints they needed. It sets when it comes back."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "item_id": {"type": "string", "minLength": 1, "maxLength": 64},
                    "result": {"type": "string", "enum": ["right", "partly", "wrong"]},
                    "hints": {"type": "integer", "minimum": 0, "maximum": 10},
                },
                "required": ["item_id", "result"],
                "additionalProperties": False,
            },
            handler=recall_result,
            effect="write",
            summary=lambda a: f"Recorded a recall answer ({a.get('result', '')})",
        ),
        Tool(
            name="search_conversations",
            description=(
                "Search the owner's earlier conversations by keywords, when they refer to"
                " something discussed before. Returns matching messages with their thread and"
                " date."
            ),
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string", "minLength": 2, "maxLength": 200}},
                "required": ["query"],
                "additionalProperties": False,
            },
            handler=search_conversations,
            summary=lambda a: f"Looked back through conversations for {a.get('query', '')}"[:120],
        ),
        Tool(
            name="save_decision",
            description=(
                "Save a decision the owner has made to their decision journal: the question,"
                " the options, the choice (one of the options), the assumptions, and an"
                " optional review date (YYYY-MM-DD) that becomes a to-do."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "question": text,
                    "options": {**items, "minItems": 2, "maxItems": 6},
                    "chosen": {"type": "string", "minLength": 1, "maxLength": 300},
                    "assumptions": {**items, "maxItems": 8},
                    "experiment": text,
                    "expected": text,
                    "review_on": {"type": "string", "minLength": 10, "maxLength": 10},
                },
                "required": ["question", "options", "chosen"],
                "additionalProperties": False,
            },
            handler=save_decision,
            effect="write",
            summary=lambda a: f"Saved a decision: {a.get('chosen', '')}"[:120],
        ),
        Tool(
            name="save_reflection",
            description=(
                "Keep a reflection the owner shared about their day or how they feel, in their"
                " own words, with one small next step if they agreed to one. Personal: Me only."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "minLength": 1, "maxLength": 4000},
                    "next_step": {"type": "string", "minLength": 1, "maxLength": 300},
                },
                "required": ["text"],
                "additionalProperties": False,
            },
            handler=save_reflection,
            effect="write",
            summary=lambda _: "Kept your reflection",
        ),
        Tool(
            name="propose_memory",
            description=(
                "Offer to remember a lasting fact or preference the owner stated (how they like"
                " examples, a deadline, their tools, a constraint). It is kept only after they"
                " confirm. Not for passing details or anything they did not say."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["preference", "fact", "difficulty", "strength", "note"],
                    },
                    "text": {"type": "string", "minLength": 1, "maxLength": 300},
                    "scope": {"type": "string", "enum": ["everywhere", "this_workspace"]},
                },
                "required": ["kind", "text"],
                "additionalProperties": False,
            },
            handler=propose_memory,
            effect="propose",
            summary=lambda a: f"Offered to remember: {a.get('text', '')}"[:120],
        ),
        Tool(
            name="accept_suggestion",
            description=(
                "Accept a suggestion (kind action), a memory proposal (kind memory) or an About"
                " me proposal (kind about_me) when the owner clearly says yes to it in their"
                " latest message. Never on a maybe."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["action", "memory", "about_me"]},
                    "id": {"type": "string", "minLength": 1, "maxLength": 64},
                },
                "required": ["kind", "id"],
                "additionalProperties": False,
            },
            handler=accept_suggestion,
            effect="write",
            summary=lambda a: {"memory": "Remembered it", "about_me": "Updated About me"}.get(
                a.get("kind"), "Added it"
            ),
        ),
        Tool(
            name="propose_about_me",
            description=(
                "Propose an About me field from what the owner just told you about their life:"
                " goals (list of short items), work_hours and work_location (by weekday mon..sun),"
                " routine (wake, morning, lunch, evening, night, sleep to a time like 07:30),"
                " weekly_availability (study minutes by weekday), motivators, avoid_topics."
                ' `value` is JSON for that field, e.g. ["Get better at DSA"] or'
                ' {"mon": "09:30-18:30"}. Only what they actually said; they confirm it.'
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "field": {"type": "string", "enum": list(ABOUT_ME_FIELDS)},
                    "value": {"type": "string", "minLength": 1, "maxLength": 2000},
                    "reason": {"type": "string", "minLength": 1, "maxLength": 300},
                },
                "required": ["field", "value", "reason"],
                "additionalProperties": False,
            },
            handler=propose_about_me,
            effect="write",
            summary=lambda a: f"Proposed for About me: {a.get('field', '').replace('_', ' ')}",
        ),
    ]


def _personal_ids(services, ctx: OwnerContext) -> list[str]:
    with services.workspaces.db.read() as conn:
        return [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM workspaces WHERE owner_id = ? AND personal = 1", (ctx.owner_id,)
            )
        ]


def _in_quiet(at: time, start: str, end: str) -> bool:
    s, e = time.fromisoformat(start), time.fromisoformat(end)
    return (s <= at or at < e) if s > e else (s <= at < e)


def find_in_conversations(
    services, ctx: OwnerContext, query: str, personal: bool, exclude_thread: str | None
) -> list[dict]:
    """Messages matching the query, best first: by its words, and by meaning when a local
    embedding model is set (the two rankings merged). Personal (Me) threads only when
    `personal`."""
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2 and w not in _COMMON]
    if not words:
        return []
    words = sorted(set(words), key=len, reverse=True)[:5]
    like = " OR ".join("lower(m.text) LIKE ?" for _ in words)
    visible = (
        "SELECT m.id, m.text, m.role, m.created_at, t.title AS thread, w.title AS workspace,"
        " t.id AS thread_id FROM messages m JOIN threads t ON t.id = m.thread_id"
        " JOIN workspaces w ON w.id = t.workspace_id"
        " WHERE m.owner_id = ? AND w.archived_at IS NULL AND (w.personal = 0 OR ?)"
        " AND m.thread_id IS NOT ? AND t.simulation=0"
    )
    scope = (ctx.owner_id, int(personal), exclude_thread)
    with services.workspaces.db.read() as conn:
        zone = _zone(conn, ctx)
        rows = conn.execute(
            f"{visible} AND ({like}) ORDER BY m.created_at DESC LIMIT 200",
            (*scope, *(f"%{w}%" for w in words)),
        ).fetchall()
        by_id = {row["id"]: row for row in rows}
        scored = sorted(
            rows,
            key=lambda row: (sum(w in row["text"].lower() for w in words), row["created_at"]),
            reverse=True,
        )
        keyword = [row["id"] for row in scored]
        close: list[str] = []
        embedder = embeddings.current()
        vector = embeddings.query_vector(embedder, query)
        if vector is not None:
            candidates = f"SELECT 'message' AS kind, id AS item_key FROM ({visible})"
            for key, _ in embeddings.nearest(
                conn, embedder.model, vector, candidates, scope, MAX_LISTED * 2
            ):
                if key not in by_id:
                    row = conn.execute(f"{visible} AND m.id = ?", (*scope, key)).fetchone()
                    if row is None:
                        continue
                    by_id[key] = row
                close.append(key)
    order = embeddings.fuse(keyword, close) if close else keyword
    hits = []
    for row in (by_id[key] for key in order[:MAX_LISTED]):
        text = " ".join(row["text"].split())
        first = min((text.lower().find(w) for w in words if w in text.lower()), default=0)
        start = max(0, first - 80)
        snippet = ("…" if start else "") + text[start : start + SNIPPET_CHARS]
        hits.append(
            {
                "thread": row["thread"],
                "workspace": row["workspace"],
                "who": "owner" if row["role"] == "user" else "assistant",
                "when": _local(row["created_at"], zone),
                "text": snippet,
            }
        )
    return hits
