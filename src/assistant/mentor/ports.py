"""Hooks into the coaching module, which owns goals and actions.

- Personal goals: `fn(conn, ctx) -> [{"id", "state"}]` for the owner's personal goals. A
  practice whose goal is listed with any state but "active" makes no suggestions. With no
  provider registered, a practice's own active/paused state decides.
- Accepting a suggestion: `fn(db, clock, ctx, suggestion: dict, request_id) -> action_id
  | None` turns it into an action. It runs outside the mentor's transaction and must be
  idempotent by request ID. With no provider, an accepted suggestion has no action.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from assistant.core.clock import Clock
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database

PersonalGoals = Callable[[sqlite3.Connection, OwnerContext], list[dict]]
AcceptSuggestion = Callable[[Database, Clock, OwnerContext, dict, str], str | None]

_personal_goals: PersonalGoals | None = None
_accept_suggestion: AcceptSuggestion | None = None


def register_personal_goals(provider: PersonalGoals | None) -> None:
    global _personal_goals
    _personal_goals = provider


def register_accept_suggestion(provider: AcceptSuggestion | None) -> None:
    global _accept_suggestion
    _accept_suggestion = provider


def goal_states(conn: sqlite3.Connection, ctx: OwnerContext) -> dict[str, str] | None:
    if _personal_goals is None:
        return None
    return {str(goal["id"]): goal.get("state", "active") for goal in _personal_goals(conn, ctx)}


def accept_suggestion(
    db: Database, clock: Clock, ctx: OwnerContext, suggestion: dict, request_id: str
) -> str | None:
    if _accept_suggestion is None:
        return None
    return _accept_suggestion(db, clock, ctx, suggestion, request_id)
