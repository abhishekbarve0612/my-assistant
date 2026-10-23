"""Onboarding: a short first conversation that fills About me through proposals.

Each turn answers the owner and may propose profile fields from what they actually said.
Proposals wait on the About me page for the owner to accept or correct; onboarding never
writes the profile itself. With a paid model the onboarding policy (Task 13) leads the
conversation; in demo mode a fixed set of questions walks through the same topics, one at a
time, and proposes nothing. Crisis language gets the care response either way.

A turn is idempotent by request ID: a retry returns the stored turn without a second call.
"""

from __future__ import annotations

import json
import sqlite3
import uuid

from assistant.agent.contracts import ModelMessage, ModelPort, is_live, model_for
from assistant.agent.policies import care_block, policy
from assistant.agent.structured import run_policy
from assistant.continuity.profile import ProfileProposal, ProfileService, profile_json
from assistant.continuity.scope import clean_text
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.mentor.service import CARE_RESPONSE, is_crisis
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService

HISTORY_TURNS = 6
# Demo mode's questions, in order, with the profile field each one fills.
QUESTIONS = (
    ("work_hours", "What are your usual working hours, and on which days?"),
    ("work_location", "Where do you usually work on each of those days: office, home, or both?"),
    ("routine", "Roughly when do you wake up, have lunch, and aim to be asleep?"),
    (
        "weekly_availability",
        "How many minutes could you give to study on a normal weekday, and on weekends?",
    ),
    ("goals", "What are one or two things you would like to get better at right now?"),
    (
        "style",
        "How should I point out problems: gentle, direct, or blunt? And English or Hinglish?",
    ),
    ("motivators", "What usually keeps you going when something gets hard?"),
    ("avoid_topics", "Is there anything you would rather I never bring up?"),
)
DONE = "That covers the basics. You can change anything in About me whenever you like."


class Onboarding:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        profiles: ProfileService,
        models: dict[str, ModelPort],
        sessions: StudySessions | None = None,
        budgets: BudgetService | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.profiles = profiles
        self.models = models
        self.sessions = sessions or StudySessions(db, clock)
        self.budgets = budgets or BudgetService(db, clock)

    async def turn(self, ctx: OwnerContext, message: str, request_id: str) -> dict:
        if not request_id:
            raise DomainError("request_id_required", "A request ID is required for this change.")
        message = clean_text(message, "A message", 4_000)
        stored = self._stored(ctx, request_id)
        if stored is not None:
            if stored["message"] != message:
                raise DomainError(
                    "request_id_conflict", "This request ID was already used for another message."
                )
            return stored
        crisis = is_crisis(message)
        settings = SettingsService(self.db, self.clock).get(ctx)
        pol = policy("onboarding", settings)
        model = model_for(self.models, pol.tier, pol.name)
        turn_id = uuid.uuid4().hex
        topic, proposals = None, []
        if is_live(model):
            reply, proposals = await self._ask(ctx, pol, model, message, crisis, request_id)
            proposals = self._propose(ctx, proposals, turn_id, request_id)
        else:
            topic, reply = self._next_question(ctx)
        with self.db.write() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO onboarding_turns (id, owner_id, request_id, topic,"
                " message, reply, care, proposals_json, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    turn_id,
                    ctx.owner_id,
                    request_id,
                    topic,
                    message,
                    reply,
                    int(crisis),
                    json.dumps(proposals),
                    stamp(self.clock.now()),
                ),
            )
        return self._stored(ctx, request_id)

    def history(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM onboarding_turns WHERE owner_id = ? ORDER BY created_at, rowid",
                (ctx.owner_id,),
            ).fetchall()
        return [_turn(row) for row in rows]

    async def _ask(
        self,
        ctx: OwnerContext,
        pol,
        model: ModelPort,
        message: str,
        crisis: bool,
        request_id: str,
    ) -> tuple[str, list[dict]]:
        messages = []
        for past in self.history(ctx)[-HISTORY_TURNS:]:
            messages.append(ModelMessage.text("user", past["message"]))
            messages.append(ModelMessage.text("assistant", past["reply"]))
        messages.append(ModelMessage.text("user", message))
        about = json.dumps(profile_json(self.profiles.get(ctx)), sort_keys=True)
        volatile = [care_block().text] if crisis else []
        request = pol.request(
            messages,
            slow=f"About me so far (JSON): {about}",
            volatile="\n\n".join(volatile),
            attribution={"kind": "onboarding"},
        )
        result = await run_policy(
            ctx,
            pol,
            request,
            model,
            budgets=self.budgets,
            study_session_id=self.sessions.current(ctx),
            request_id=f"{request_id}:onboarding",
        )
        return result.data["reply"], result.data["proposals"]

    def _propose(
        self, ctx: OwnerContext, proposals: list[dict], turn_id: str, request_id: str
    ) -> list[dict]:
        """Store the model's proposals that validate; the owner decides on each."""
        made = []
        for i, item in enumerate(proposals):
            try:
                value = json.loads(item["value"])
            except json.JSONDecodeError:
                value = item["value"]
            try:
                made.append(
                    self.profiles.propose(
                        ctx,
                        ProfileProposal(item["field"], value, item["reason"], turn_id),
                        f"{request_id}:proposal:{i}",
                    )
                )
            except DomainError as exc:
                if exc.code != "invalid":
                    raise
        return made

    def _next_question(self, ctx: OwnerContext) -> tuple[str | None, str]:
        profile = profile_json(self.profiles.get(ctx))
        asked = {turn["topic"] for turn in self.history(ctx)}
        for topic, question in QUESTIONS:
            filled = topic != "style" and bool(profile.get(topic))
            if topic not in asked and not filled:
                return topic, question
        return None, DONE

    def _stored(self, ctx: OwnerContext, request_id: str) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM onboarding_turns WHERE owner_id = ? AND request_id = ?",
                (ctx.owner_id, request_id),
            ).fetchone()
        return _turn(row) if row else None


def _turn(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "topic": row["topic"],
        "message": row["message"],
        "reply": row["reply"],
        "care_response": CARE_RESPONSE if row["care"] else None,
        "proposals": json.loads(row["proposals_json"]),
        "created_at": row["created_at"],
    }
