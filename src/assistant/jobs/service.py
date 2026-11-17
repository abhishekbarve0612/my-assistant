"""The durable job queue: transactional claims, leases, retries, and safe publication.

A worker claims a job with a 60-second lease and renews it with heartbeats. If a lease
expires, a job that never dispatched paid work is queued again (at most two attempts in
all); a job that did dispatch becomes needs_reconciliation and is never re-run
automatically, because the provider may already have billed it. Its budget reservation is
left exactly as it was.

`finish` rechecks cancellation, the lease, the workspace, and the input revision in the
same transaction that publishes the result, so a cancelled or stale result never replaces
the owner's current work.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

LEASE = timedelta(seconds=60)
HEARTBEAT_SECONDS = 15
RUNTIME_LIMIT_SECONDS = 180
MAX_ATTEMPTS = 2
TERMINAL = {"succeeded", "failed", "cancelled", "needs_reconciliation"}
# Small background jobs nobody waits on: a bookmark, the week's word, link enrichment, the
# memory pass, recall proposals. Each costs a fraction of a cent and the next sweep or tick
# does the work again, so a lost one is simply failed, not held for reconciliation forever.
# Their budget reservation is still left as it was.
BACKGROUND_KINDS = frozenset(
    {"write_bookmark", "word_week", "retrieval.enrich", "memory.pass", "recall_proposals"}
)

Publish = Callable[[sqlite3.Connection], None]
RevisionOf = Callable[[sqlite3.Connection], str | None]


@dataclass(frozen=True)
class Job:
    id: str
    owner_id: str
    workspace_id: str | None
    kind: str
    payload: dict
    request_id: str
    input_revision: str | None
    study_session_id: str | None
    origin_turn_id: str | None
    reservation_id: str | None
    state: str
    attempts: int
    dispatched: bool
    result: dict | None
    error: dict | None
    created_at: str
    updated_at: str

    @property
    def ctx(self) -> OwnerContext:
        return OwnerContext(owner_id=self.owner_id, auth_session_id=f"job:{self.id}")

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "workspace_id": self.workspace_id,
            "kind": self.kind,
            "state": self.state,
            "attempts": self.attempts,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Job:
        return cls(
            id=row["id"],
            owner_id=row["owner_id"],
            workspace_id=row["workspace_id"],
            kind=row["kind"],
            payload=json.loads(row["payload_json"]),
            request_id=row["request_id"],
            input_revision=row["input_revision"],
            study_session_id=row["study_session_id"],
            origin_turn_id=row["origin_turn_id"],
            reservation_id=row["reservation_id"],
            state=row["state"],
            attempts=row["attempts"],
            dispatched=row["dispatched_at"] is not None,
            result=json.loads(row["result_json"]) if row["result_json"] else None,
            error=json.loads(row["error_json"]) if row["error_json"] else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


def _canonical(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class JobService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def enqueue(
        self,
        ctx: OwnerContext,
        workspace_id: str | None,
        kind: str,
        payload: dict,
        request_id: str,
        input_revision: str | None = None,
        *,
        study_session_id: str | None = None,
        origin_turn_id: str | None = None,
    ) -> Job:
        with self.db.write() as conn:
            job_id = queue_in(
                conn,
                ctx,
                stamp(self.clock.now()),
                workspace_id,
                kind,
                payload,
                request_id,
                input_revision,
                study_session_id=study_session_id,
                origin_turn_id=origin_turn_id,
            )
            return self._load(conn, job_id)

    def get(self, ctx: OwnerContext, job_id: str) -> Job:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE id = ? AND owner_id = ?", (job_id, ctx.owner_id)
            ).fetchone()
        if row is None:
            raise DomainError("not_found", "That job was not found.")
        return Job.from_row(row)

    def claim(self, worker_id: str) -> Job | None:
        now = self.clock.now()
        with self.db.write() as conn:
            self._recover_expired(conn, now)
            row = conn.execute(
                "SELECT id FROM jobs WHERE state = 'queued'"
                " AND (not_before IS NULL OR not_before <= ?) ORDER BY created_at, rowid LIMIT 1",
                (stamp(now),),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE jobs SET state = 'running', attempts = attempts + 1, lease_owner = ?,"
                " lease_expires_at = ?, updated_at = ? WHERE id = ?",
                (worker_id, stamp(now + LEASE), stamp(now), row["id"]),
            )
            return self._load(conn, row["id"])

    def heartbeat(self, job_id: str, worker_id: str) -> bool:
        """Renew the lease. False means the worker lost it or the job was cancelled."""
        now = self.clock.now()
        with self.db.write() as conn:
            if not self._holds_lease(conn, job_id, worker_id, now):
                return False
            conn.execute(
                "UPDATE jobs SET lease_expires_at = ?, updated_at = ? WHERE id = ?",
                (stamp(now + LEASE), stamp(now), job_id),
            )
            return True

    def mark_dispatch(self, job_id: str, worker_id: str, reservation_id: str | None) -> bool:
        """Record, before any network call, that paid work is about to be sent."""
        now = self.clock.now()
        with self.db.write() as conn:
            if not self._holds_lease(conn, job_id, worker_id, now):
                return False
            conn.execute(
                "UPDATE jobs SET dispatched_at = ?, reservation_id = COALESCE(?, reservation_id),"
                " updated_at = ? WHERE id = ?",
                (stamp(now), reservation_id, stamp(now), job_id),
            )
            return True

    def finish(
        self,
        job: Job,
        worker_id: str,
        result: dict,
        *,
        publish: Publish | None = None,
        revision_of: RevisionOf | None = None,
    ) -> Job:
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT state, lease_owner, workspace_id FROM jobs WHERE id = ?", (job.id,)
            ).fetchone()
            if row is None:
                return job  # deleted with its data while it ran; nothing left to settle
            if not self._holds_lease(conn, job.id, worker_id, self.clock.now()):
                return self._load(conn, job.id)  # cancelled, or another worker owns it now
            if row["workspace_id"] is not None and not _workspace_live(
                conn, job.owner_id, row["workspace_id"]
            ):
                self._settle(conn, job.id, "cancelled", now, error={"code": "scope_gone"})
                return self._load(conn, job.id)
            if revision_of is not None and job.input_revision is not None:
                current = revision_of(conn)
                if current != job.input_revision:
                    error = {
                        "code": "stale_input",
                        "message": "The input changed while this job ran; its result was kept"
                        " out of your current work.",
                    }
                    self._settle(conn, job.id, "failed", now, error=error)
                    return self._load(conn, job.id)
            if publish is not None:
                publish(conn)
            self._settle(conn, job.id, "succeeded", now, result=result)
            return self._load(conn, job.id)

    def fail(
        self, job: Job, worker_id: str, message: str, *, retryable: bool, code: str = "error"
    ) -> Job:
        """Record a failure. Only a known-safe failure before any dispatch is retried."""
        now = stamp(self.clock.now())
        error = {"code": code, "message": message}
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT state, lease_owner, attempts, max_attempts, dispatched_at"
                " FROM jobs WHERE id = ?",
                (job.id,),
            ).fetchone()
            if row is None:
                return job  # deleted with its data while it ran; nothing left to settle
            if row["state"] != "running" or row["lease_owner"] != worker_id:
                return self._load(conn, job.id)
            if row["dispatched_at"] is not None:
                state = "failed" if job.kind in BACKGROUND_KINDS else "needs_reconciliation"
                self._settle(conn, job.id, state, now, error=error)
            elif retryable and row["attempts"] < row["max_attempts"]:
                self._settle(conn, job.id, "queued", now, error=error)
            else:
                self._settle(conn, job.id, "failed", now, error=error)
            return self._load(conn, job.id)

    def defer(self, job: Job, worker_id: str, until: datetime) -> Job:
        """Put a running job back in the queue until `until`, without using up an attempt.
        For a job waiting on a batch result; the batch record keeps its dispatch and hold."""
        now = self.clock.now()
        with self.db.write() as conn:
            if not self._holds_lease(conn, job.id, worker_id, now):
                return self._load(conn, job.id)
            conn.execute(
                "UPDATE jobs SET state = 'queued', attempts = MAX(attempts - 1, 0),"
                " lease_owner = NULL, lease_expires_at = NULL, dispatched_at = NULL,"
                " not_before = ?, updated_at = ? WHERE id = ?",
                (stamp(until), stamp(now), job.id),
            )
            return self._load(conn, job.id)

    def cancel(self, ctx: OwnerContext, job_id: str) -> Job:
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT state FROM jobs WHERE id = ? AND owner_id = ?", (job_id, ctx.owner_id)
            ).fetchone()
            if row is None:
                raise DomainError("not_found", "That job was not found.")
            if row["state"] in {"queued", "running"}:
                self._settle(conn, job_id, "cancelled", now)
            return self._load(conn, job_id)

    def _recover_expired(self, conn: sqlite3.Connection, now: datetime) -> None:
        expired = conn.execute(
            "SELECT id, kind, attempts, max_attempts, dispatched_at FROM jobs"
            " WHERE state = 'running' AND lease_expires_at < ?",
            (stamp(now),),
        ).fetchall()
        for row in expired:
            error = {"code": "lease_expired", "message": "The worker stopped responding."}
            if row["dispatched_at"] is not None:
                background = row["kind"] in BACKGROUND_KINDS
                state = "failed" if background else "needs_reconciliation"
            elif row["attempts"] < row["max_attempts"]:
                state = "queued"
            else:
                state = "failed"
            self._settle(conn, row["id"], state, stamp(now), error=error)

    @staticmethod
    def _holds_lease(conn: sqlite3.Connection, job_id: str, worker_id: str, now: datetime) -> bool:
        row = conn.execute(
            "SELECT 1 FROM jobs WHERE id = ? AND state = 'running' AND lease_owner = ?"
            " AND lease_expires_at >= ?",
            (job_id, worker_id, stamp(now)),
        ).fetchone()
        return row is not None

    @staticmethod
    def _settle(
        conn: sqlite3.Connection,
        job_id: str,
        state: str,
        now: str,
        *,
        result: dict | None = None,
        error: dict | None = None,
    ) -> None:
        conn.execute(
            "UPDATE jobs SET state = ?, lease_owner = NULL, lease_expires_at = NULL,"
            " result_json = COALESCE(?, result_json), error_json = COALESCE(?, error_json),"
            " updated_at = ? WHERE id = ?",
            (
                state,
                json.dumps(result) if result is not None else None,
                json.dumps(error) if error is not None else None,
                now,
                job_id,
            ),
        )

    @staticmethod
    def _load(conn: sqlite3.Connection, job_id: str) -> Job:
        return Job.from_row(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())


def _workspace_live(conn: sqlite3.Connection, owner_id: str, workspace_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ? AND archived_at IS NULL",
        (workspace_id, owner_id),
    ).fetchone()
    return row is not None


def queue_in(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    now: str,
    workspace_id: str | None,
    kind: str,
    payload: dict,
    request_id: str,
    input_revision: str | None = None,
    *,
    study_session_id: str | None = None,
    origin_turn_id: str | None = None,
) -> str:
    """Queue a job inside the caller's transaction (a job's publish step can queue the next
    one this way). A request ID used before returns that job; its id is returned."""
    if not request_id:
        raise DomainError("request_id_required", "A request ID is required for this change.")
    payload_json = _canonical(payload)
    existing = conn.execute(
        "SELECT * FROM jobs WHERE owner_id = ? AND request_id = ?",
        (ctx.owner_id, request_id),
    ).fetchone()
    if existing is not None:
        if existing["kind"] != kind or existing["payload_json"] != payload_json:
            raise DomainError(
                "request_id_conflict",
                "This request ID was already used for a different job.",
            )
        return existing["id"]
    if workspace_id is not None and not _workspace_live(conn, ctx.owner_id, workspace_id):
        raise DomainError("not_found", "That workspace was not found.")
    job_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO jobs (id, owner_id, workspace_id, kind, payload_json, request_id,"
        " input_revision, study_session_id, origin_turn_id, state, max_attempts,"
        " created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?)",
        (
            job_id,
            ctx.owner_id,
            workspace_id,
            kind,
            payload_json,
            request_id,
            input_revision,
            study_session_id,
            origin_turn_id,
            MAX_ATTEMPTS,
            now,
            now,
        ),
    )
    return job_id
