"""Sealed copies of the Study Coach's model calls, kept 30 days so a run can be replayed.

A run is one Send Now request, one scheduled teacher job, or one reply read. Each call in
it (the repair round included) is stored with its request and reply, encrypted with the
owner's study-vault key: coach prompts hold vault data, so unlike chat traces they never
sit on disk in the clear. Recording never breaks the coach; a failure is logged.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from assistant.agent.contracts import ModelRequest
from assistant.agent.trace import request_from_json, request_to_json
from assistant.core.clock import Clock, stamp
from assistant.core.db import Database
from assistant.study_coach.vault import EncryptedStudyVault

log = logging.getLogger(__name__)

RETAIN = timedelta(days=30)


class CoachTrace:
    """Records the calls of one run, and which model answered each stage."""

    def __init__(
        self, db: Database, clock: Clock, vault: EncryptedStudyVault,
        owner_id: str, run_id: str, kind: str,
    ) -> None:
        self.db, self.clock, self.vault = db, clock, vault
        self.owner_id, self.run_id, self.kind = owner_id, run_id, kind
        self.models: dict[str, str] = {}

    def __call__(self, stage: str, model: str, request: ModelRequest, reply: dict) -> None:
        self.models[stage.split(":")[0]] = model
        try:
            nonce, sealed = self.vault.seal(
                self.owner_id, {"request": request_to_json(request), "reply": reply},
            )
            now = self.clock.now()
            with self.db.write() as conn:
                seq = conn.execute(
                    "SELECT COUNT(*) FROM study_traces WHERE owner_id = ? AND run_id = ?",
                    (self.owner_id, self.run_id),
                ).fetchone()[0]
                conn.execute(
                    "INSERT INTO study_traces (id, owner_id, run_id, kind, seq, stage, model,"
                    " nonce, sealed, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (uuid.uuid4().hex, self.owner_id, self.run_id, self.kind, seq, stage,
                     model, nonce, sealed, stamp(now)),
                )
                conn.execute(
                    "DELETE FROM study_traces WHERE created_at < ?", (stamp(now - RETAIN),),
                )
        except Exception:
            log.exception("could not store the Study Coach trace of run %s", self.run_id)


def recent_runs(db: Database, owner_id: str, limit: int = 20) -> list[dict]:
    with db.read() as conn:
        rows = conn.execute(
            "SELECT run_id, kind, MIN(created_at) AS at, COUNT(*) AS calls,"
            " GROUP_CONCAT(stage, ', ') AS stages FROM study_traces WHERE owner_id = ?"
            " GROUP BY run_id ORDER BY at DESC LIMIT ?",
            (owner_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


class StudyTraceStore:
    """Reads one owner's sealed runs in the shape `agent.replay` expects of a trace store."""

    def __init__(self, db: Database, vault: EncryptedStudyVault, owner_id: str) -> None:
        self.db, self.vault, self.owner_id = db, vault, owner_id

    def calls(self, run_id: str) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT seq, stage, model, nonce, sealed, created_at FROM study_traces"
                " WHERE owner_id = ? AND run_id = ? ORDER BY seq",
                (self.owner_id, run_id),
            ).fetchall()
        calls = []
        for row in rows:
            opened = self.vault.unseal(self.owner_id, row["nonce"], row["sealed"])
            request = request_from_json(opened["request"])
            calls.append({
                "round": row["seq"], "stage": row["stage"], "model": row["model"],
                "tier": request.tier, "request": request, "reply": opened["reply"],
                "created_at": row["created_at"],
            })
        return calls
