"""Study sessions and the shared session/day spending ledger.

Before any paid call, the caller reserves a conservative upper bound. Admission checks the
current study session's limit and the owner's local-day limit in one immediate
transaction, so concurrent turns and jobs can never commit more than either limit allows.
After the call, `reconcile` records what happened:

- observed usage charges the actual amount and frees the rest of the hold;
- missing usage keeps the whole hold charged (unknown is never reported as free);
- a call that was never dispatched releases the hold;
- actual cost above the hold is a ledger discrepancy, and paid dispatch stops until the
  owner acknowledges it.

A reservation keeps the local day it was made on, even if the call finishes after midnight.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from chatty.pricing import PRICES_AS_OF

IDLE_CLOSE = timedelta(minutes=30)


def _owner_timezone(conn: sqlite3.Connection, ctx: OwnerContext) -> str:
    row = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
    if row is None:
        raise DomainError("not_found", "That owner was not found.")
    return row["timezone"]


class StudySessions:
    """One current study session per owner, shared by every workspace and tab.

    `current` is for foreground actions and keeps the session open; `peek` is for
    background work and never does. A session closes explicitly or after 30 idle minutes;
    its records are kept.
    """

    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def current(self, ctx: OwnerContext) -> str:
        now = self.clock.now()
        with self.db.write() as conn:
            open_id = self._open(conn, ctx, now)
            if open_id is not None:
                conn.execute(
                    "UPDATE study_sessions SET last_foreground_at = ? WHERE id = ?",
                    (now.isoformat(), open_id),
                )
                return open_id
            session_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO study_sessions (id, owner_id, started_at, last_foreground_at)"
                " VALUES (?, ?, ?, ?)",
                (session_id, ctx.owner_id, now.isoformat(), now.isoformat()),
            )
            return session_id

    def peek(self, ctx: OwnerContext) -> str | None:
        with self.db.write() as conn:
            return self._open(conn, ctx, self.clock.now())

    def close(self, ctx: OwnerContext) -> None:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE study_sessions SET closed_at = ? WHERE owner_id = ? AND closed_at IS NULL",
                (self.clock.now().isoformat(), ctx.owner_id),
            )

    @staticmethod
    def _open(conn: sqlite3.Connection, ctx: OwnerContext, now: datetime) -> str | None:
        """The open session, closing it first if it has been idle too long."""
        row = conn.execute(
            "SELECT id, last_foreground_at FROM study_sessions"
            " WHERE owner_id = ? AND closed_at IS NULL",
            (ctx.owner_id,),
        ).fetchone()
        if row is None:
            return None
        idle_until = datetime.fromisoformat(row["last_foreground_at"]) + IDLE_CLOSE
        if now > idle_until:
            conn.execute(
                "UPDATE study_sessions SET closed_at = ? WHERE id = ?",
                (idle_until.isoformat(), row["id"]),
            )
            return None
        return row["id"]


@dataclass(frozen=True)
class Reservation:
    id: str
    study_session_id: str
    local_day: str
    held_microusd: int


@dataclass(frozen=True)
class UsageOutcome:
    """What a reserved call cost. None means the provider reported no usable usage."""

    actual_microusd: int | None
    dispatched: bool = True
    usage: dict | None = None


def _budget_exceeded(scope: str, limit: int, committed: int, requested: int) -> DomainError:
    return DomainError(
        "budget_exceeded",
        f"This would go over the {scope} spending limit.",
        details={
            "scope": scope,
            "limit_microusd": limit,
            "committed_microusd": committed,
            "requested_microusd": requested,
        },
    )


class BudgetService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def get_limits(self, ctx: OwnerContext) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT session_limit_microusd, day_limit_microusd FROM budget_policies"
                " WHERE owner_id = ?",
                (ctx.owner_id,),
            ).fetchone()
        return dict(row) if row else None

    def set_limits(
        self, ctx: OwnerContext, *, session_microusd: int, day_microusd: int, request_id: str
    ) -> dict:
        if session_microusd <= 0 or day_microusd <= 0:
            raise DomainError("invalid", "Spending limits must be greater than zero.")

        def mutation(conn: sqlite3.Connection) -> dict:
            conn.execute(
                "INSERT INTO budget_policies"
                " (owner_id, session_limit_microusd, day_limit_microusd, updated_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET"
                " session_limit_microusd = excluded.session_limit_microusd,"
                " day_limit_microusd = excluded.day_limit_microusd,"
                " updated_at = excluded.updated_at",
                (ctx.owner_id, session_microusd, day_microusd, self.clock.now().isoformat()),
            )
            return {"session_limit_microusd": session_microusd, "day_limit_microusd": day_microusd}

        payload = {"session": session_microusd, "day": day_microusd}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "budgets.set", payload, mutation, self.clock)

    def reserve(
        self,
        ctx: OwnerContext,
        study_session_id: str,
        upper_bound_microusd: int,
        request_id: str,
        purpose: str = "conversation",
    ) -> Reservation:
        if upper_bound_microusd < 0:
            raise DomainError("invalid", "A cost bound cannot be negative.")
        if not request_id:
            raise DomainError("request_id_required", "A request ID is required for this change.")
        now = self.clock.now()
        with self.db.write() as conn:
            existing = conn.execute(
                "SELECT id, study_session_id, local_day, held_microusd FROM budget_reservations"
                " WHERE owner_id = ? AND request_id = ?",
                (ctx.owner_id, request_id),
            ).fetchone()
            if existing is not None:
                if existing["held_microusd"] != upper_bound_microusd:
                    raise DomainError(
                        "request_id_conflict",
                        "This request ID was already used for a different reservation.",
                    )
                return Reservation(**dict(existing))

            policy = conn.execute(
                "SELECT session_limit_microusd, day_limit_microusd FROM budget_policies"
                " WHERE owner_id = ?",
                (ctx.owner_id,),
            ).fetchone()
            if policy is None:
                raise DomainError(
                    "budget_not_configured",
                    "Set a session and daily spending limit before using a paid model.",
                )
            if conn.execute(
                "SELECT 1 FROM budget_discrepancies WHERE owner_id = ? AND acknowledged_at IS NULL",
                (ctx.owner_id,),
            ).fetchone():
                raise DomainError(
                    "budget_blocked",
                    "A call cost more than its reservation. Review usage before paid calls resume.",
                )
            if not conn.execute(
                "SELECT 1 FROM study_sessions WHERE id = ? AND owner_id = ?",
                (study_session_id, ctx.owner_id),
            ).fetchone():
                raise DomainError("not_found", "That study session was not found.")

            local_day = self.clock.local_date(_owner_timezone(conn, ctx)).isoformat()
            session_committed = self._committed(conn, ctx, "study_session_id", study_session_id)
            day_committed = self._committed(conn, ctx, "local_day", local_day)
            session_limit = policy["session_limit_microusd"]
            day_limit = policy["day_limit_microusd"]
            if session_committed + upper_bound_microusd > session_limit:
                raise _budget_exceeded(
                    "session", session_limit, session_committed, upper_bound_microusd
                )
            if day_committed + upper_bound_microusd > day_limit:
                raise _budget_exceeded("day", day_limit, day_committed, upper_bound_microusd)

            reservation = Reservation(
                id=uuid.uuid4().hex,
                study_session_id=study_session_id,
                local_day=local_day,
                held_microusd=upper_bound_microusd,
            )
            conn.execute(
                "INSERT INTO budget_reservations (id, owner_id, study_session_id, local_day,"
                " request_id, purpose, held_microusd, charged_microusd, state, price_as_of,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'held', ?, ?)",
                (
                    reservation.id,
                    ctx.owner_id,
                    study_session_id,
                    local_day,
                    request_id,
                    purpose,
                    upper_bound_microusd,
                    upper_bound_microusd,
                    PRICES_AS_OF,
                    now.isoformat(),
                ),
            )
            return reservation

    def reconcile(self, ctx: OwnerContext, reservation_id: str, outcome: UsageOutcome) -> None:
        now = self.clock.now().isoformat()
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT held_microusd, state FROM budget_reservations"
                " WHERE id = ? AND owner_id = ?",
                (reservation_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise DomainError("not_found", "That reservation was not found.")
            if row["state"] != "held":
                return  # already reconciled; the first outcome stands
            held = row["held_microusd"]
            if not outcome.dispatched:
                state, charged = "released", 0
            elif outcome.actual_microusd is None:
                state, charged = "missing", held
            else:
                if outcome.actual_microusd < 0:
                    raise DomainError("invalid", "A cost cannot be negative.")
                state, charged = "observed", outcome.actual_microusd
                if charged > held:
                    conn.execute(
                        "INSERT INTO budget_discrepancies (owner_id, reservation_id,"
                        " held_microusd, actual_microusd, created_at) VALUES (?, ?, ?, ?, ?)",
                        (ctx.owner_id, reservation_id, held, charged, now),
                    )
            conn.execute(
                "UPDATE budget_reservations SET state = ?, charged_microusd = ?,"
                " actual_microusd = ?, usage_json = ?, reconciled_at = ? WHERE id = ?",
                (
                    state,
                    charged,
                    outcome.actual_microusd if outcome.dispatched else None,
                    json.dumps(outcome.usage) if outcome.usage is not None else None,
                    now,
                    reservation_id,
                ),
            )

    def acknowledge_discrepancies(self, ctx: OwnerContext) -> None:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE budget_discrepancies SET acknowledged_at = ?"
                " WHERE owner_id = ? AND acknowledged_at IS NULL",
                (self.clock.now().isoformat(), ctx.owner_id),
            )

    def day_summary(self, ctx: OwnerContext, day: str | None = None) -> dict:
        with self.db.read() as conn:
            day = day or self.clock.local_date(_owner_timezone(conn, ctx)).isoformat()
            totals = conn.execute(
                "SELECT"
                " COALESCE(SUM(charged_microusd), 0) AS committed,"
                " COALESCE(SUM(CASE WHEN state = 'observed' THEN charged_microusd END), 0)"
                "   AS observed,"
                " COALESCE(SUM(CASE WHEN state IN ('held', 'missing') THEN held_microusd END), 0)"
                "   AS held,"
                " COALESCE(SUM(CASE WHEN state = 'held' THEN held_microusd END), 0) AS pending,"
                " COALESCE(SUM(state = 'missing'), 0) AS missing"
                " FROM budget_reservations WHERE owner_id = ? AND local_day = ?",
                (ctx.owner_id, day),
            ).fetchone()
            discrepancies = conn.execute(
                "SELECT reservation_id, held_microusd, actual_microusd, created_at"
                " FROM budget_discrepancies WHERE owner_id = ? AND acknowledged_at IS NULL"
                " ORDER BY id",
                (ctx.owner_id,),
            ).fetchall()
        limits = self.get_limits(ctx)
        return {
            "day": day,
            "day_limit_microusd": limits["day_limit_microusd"] if limits else None,
            "committed_microusd": totals["committed"],
            # Observed is what providers reported; held is an estimate still counted
            # against the limit (in flight, or usage never arrived).
            "observed_microusd": totals["observed"],
            "held_microusd": totals["held"],
            "in_flight_microusd": totals["pending"],
            "missing_usage_count": totals["missing"],
            "discrepancies": [
                {
                    **dict(d),
                    "overage_microusd": d["actual_microusd"] - d["held_microusd"],
                }
                for d in discrepancies
            ],
        }

    @staticmethod
    def _committed(conn: sqlite3.Connection, ctx: OwnerContext, column: str, value: str) -> int:
        assert column in {"study_session_id", "local_day"}
        return conn.execute(
            f"SELECT COALESCE(SUM(charged_microusd), 0) FROM budget_reservations"
            f" WHERE owner_id = ? AND {column} = ?",
            (ctx.owner_id, value),
        ).fetchone()[0]
