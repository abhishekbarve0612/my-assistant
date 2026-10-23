"""Model calls sent through a provider's batch API (V4 task H5).

Background work nobody is waiting on (an exercise prepared ahead of time, a study guide marked
"no rush") goes through the Message Batches API, which costs about half as much and usually
finishes within hours. A batched call is one row here, keyed by the call (job and policy), so
a job that waits and runs again picks up the same call instead of sending it twice:

1. The first run reserves the budget, submits the request and defers the job.
2. Each later run asks the provider whether the batch has ended. Until it has, the job is
   deferred again, a little longer each time.
3. Once it has, the result is stored as the same events a streamed call would give, so the
   caller reconciles and checks it exactly as it would a normal call. A job that runs again
   after that (because a later call deferred it) reads the stored result; it is never
   reconciled twice.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import timedelta

from assistant.agent.contracts import ModelEvent, ModelPort, ModelRequest
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import Deferred

# How long to wait before asking again, by how many times we have asked already.
POLL_SECONDS = (60, 120, 300, 600, 900)


@dataclass(frozen=True)
class BatchCall:
    id: str
    reservation_id: str | None
    events: list[ModelEvent] | None
    reconciled: bool


def custom_id(call_key: str) -> str:
    # Batch request IDs allow letters, digits, - and _ only, up to 64 characters.
    return hashlib.sha256(call_key.encode()).hexdigest()[:40]


class Batches:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def find(self, ctx: OwnerContext, call_key: str) -> BatchCall | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM model_batches WHERE owner_id = ? AND call_key = ?",
                (ctx.owner_id, call_key),
            ).fetchone()
        if row is None:
            return None
        events = None
        if row["events_json"] is not None:
            events = [ModelEvent(e["type"], e["payload"]) for e in json.loads(row["events_json"])]
        return BatchCall(row["id"], row["reservation_id"], events, bool(row["reconciled"]))

    async def submit(
        self,
        ctx: OwnerContext,
        model: ModelPort,
        request: ModelRequest,
        call_key: str,
        reservation_id: str | None,
        job_id: str | None,
    ) -> None:
        """Send the request and defer the job. The row is written first, so a crash during
        the submit leaves a record of a call that may have been sent."""
        now = self.clock.now()
        row_id, cid = uuid.uuid4().hex, custom_id(call_key)
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO model_batches (id, owner_id, job_id, call_key, custom_id, model,"
                " state, reservation_id, submitted_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'submitted', ?, ?)",
                (row_id, ctx.owner_id, job_id, call_key, cid, model.model, reservation_id,
                 stamp(now)),
            )  # fmt: skip
        try:
            provider_id = await model.submit_batch(request, cid)
        except Exception:
            # Not known to be queued: forget the call, so its job settles like any failure.
            with self.db.write() as conn:
                conn.execute("DELETE FROM model_batches WHERE id = ?", (row_id,))
            raise
        with self.db.write() as conn:
            conn.execute(
                "UPDATE model_batches SET provider_batch_id = ? WHERE id = ?", (provider_id, row_id)
            )
        raise Deferred(now + timedelta(seconds=POLL_SECONDS[0]))

    async def collect(
        self, ctx: OwnerContext, model: ModelPort, call: BatchCall, request: ModelRequest
    ) -> list:
        """The call's events once its batch has ended; defers the job until then."""
        if call.events is not None:
            return call.events
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM model_batches WHERE id = ?", (call.id,)).fetchone()
        now = self.clock.now()
        events = None
        if row["provider_batch_id"]:
            events = await model.batch_events(request, row["provider_batch_id"], row["custom_id"])
        if events is None:
            wait = POLL_SECONDS[min(row["polls"], len(POLL_SECONDS) - 1)]
            with self.db.write() as conn:
                conn.execute("UPDATE model_batches SET polls = polls + 1 WHERE id = ?", (call.id,))
            raise Deferred(now + timedelta(seconds=wait))
        stored = json.dumps([{"type": e.type, "payload": e.payload} for e in events])
        with self.db.write() as conn:
            conn.execute(
                "UPDATE model_batches SET state = 'ended', events_json = ?, ended_at = ?"
                " WHERE id = ?",
                (stored, stamp(now), call.id),
            )
        return events

    def mark_reconciled(self, call_id: str) -> None:
        with self.db.write() as conn:
            conn.execute("UPDATE model_batches SET reconciled = 1 WHERE id = ?", (call_id,))
