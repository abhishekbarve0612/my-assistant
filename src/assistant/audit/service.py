"""Durable incremental coverage, source validation and owner-visible audit results."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import defaultdict
from itertools import zip_longest

from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.jobs.service import queue_in
from assistant.usage.service import StudySessions

AUDIT_VERSION = "feedback-audit-v1"
TURNS_PER_UNIT = 4
UNIT_TEXT_CHARS = 24_000
ACTIVE = ("queued", "running")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def source_signature(conn, workspace_id):
    return digest(
        [
            tuple(row)
            for row in conn.execute(
                "SELECT s.thread_id,s.generation FROM audit_sources s JOIN threads t "
                "ON t.id=s.thread_id WHERE t.workspace_id=? ORDER BY s.thread_id",
                (workspace_id,),
            )
        ]
    )


def require_run(conn, ctx, run_id):
    row = conn.execute(
        "SELECT * FROM audit_runs WHERE id=? AND owner_id=?", (run_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That audit was not found.")
    return row


def unresolved_paid_call(conn, owner_id, run_id=None):
    """Audit calls have no mutation tools; only unsettled paid dispatches block retries."""
    return (
        conn.execute(
            "SELECT 1 FROM audit_charges c JOIN jobs j "
            "ON j.reservation_id=c.reservation_id AND j.owner_id=c.owner_id "
            "LEFT JOIN budget_reservations b ON b.id=c.reservation_id "
            "WHERE c.owner_id=? AND (? IS NULL OR c.run_id=?) "
            "AND (j.state='needs_reconciliation' OR "
            "(j.state='cancelled' AND j.dispatched_at IS NOT NULL) OR "
            "json_extract(j.result_json,'$.pause')='needs_reconciliation') "
            "AND (b.id IS NULL OR (b.state!='released' AND b.actual_microusd IS NULL))",
            (owner_id, run_id, run_id),
        ).fetchone()
        is not None
    )


def valid_unit(conn, unit):
    row = conn.execute(
        "SELECT s.generation,w.archived_at FROM audit_sources s JOIN threads t ON "
        "t.id=s.thread_id JOIN workspaces w ON w.id=t.workspace_id WHERE "
        "s.thread_id=? AND s.owner_id=?",
        (unit["thread_id"], unit["owner_id"]),
    ).fetchone()
    turns = json.loads(unit["turns_json"])
    if row is None or row["archived_at"] or row["generation"] != unit["generation"]:
        return False
    return all(
        conn.execute(
            "SELECT 1 FROM turns WHERE id=? AND owner_id=? AND thread_id=? AND state!='running'",
            (tid, unit["owner_id"], unit["thread_id"]),
        ).fetchone()
        for tid in turns
    )


def enqueue_next(conn, run_id, now):
    run = conn.execute("SELECT * FROM audit_runs WHERE id=?", (run_id,)).fetchone()
    if run is None or run["state"] not in ACTIVE:
        return
    unit = conn.execute(
        "SELECT * FROM audit_units WHERE run_id=? AND state='pending' ORDER BY position LIMIT 1",
        (run_id,),
    ).fetchone()
    if unit is None:
        done = conn.execute(
            "SELECT COUNT(*) FROM audit_units WHERE run_id=? AND state='done'", (run_id,)
        ).fetchone()[0]
        state = "completed" if done == run["total_units"] else "paused"
        gaps = conn.execute(
            "SELECT COUNT(*) FROM audit_units WHERE run_id=? AND state='gap'", (run_id,)
        ).fetchone()[0]
        reason = "" if state == "completed" else ("coverage_gap" if gaps else "source_removed")
        conn.execute(
            "UPDATE audit_runs SET state=?,reason=?,updated_at=? WHERE id=?",
            (state, reason, now, run_id),
        )
        return
    ctx = type("Context", (), {"owner_id": run["owner_id"]})()
    job_id = queue_in(
        conn,
        ctx,
        now,
        unit["workspace_id"],
        "feedback_audit_unit",
        {"run_id": run_id, "unit_id": unit["id"]},
        f"audit:{unit['id']}:{uuid.uuid4().hex}",
        study_session_id=run["study_session_id"],
    )
    conn.execute("UPDATE audit_units SET job_id=? WHERE id=?", (job_id, unit["id"]))
    conn.execute("UPDATE audit_runs SET state='running',updated_at=? WHERE id=?", (now, run_id))


class AuditService:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    def start(self, ctx, request_id, *, workspace_ids=None, cap_microusd=None, rescan=False):
        if cap_microusd is not None and (type(cap_microusd) is not int or cap_microusd < 1):
            raise DomainError("invalid", "Enter a positive audit spending allowance.")
        session = StudySessions(self.db, self.clock).current(ctx)
        payload = {
            "workspaces": sorted(set(workspace_ids)) if workspace_ids is not None else None,
            "cap": cap_microusd,
            "rescan": rescan,
        }
        now = stamp(self.clock.now())
        with self.db.write() as conn:

            def mutation(conn):
                self._refresh(conn, ctx)
                if unresolved_paid_call(conn, ctx.owner_id):
                    raise DomainError(
                        "needs_reconciliation",
                        "A previous audit call needs reconciliation before another audit "
                        "can start.",
                    )
                active = conn.execute(
                    "SELECT id FROM audit_runs WHERE owner_id=? AND state IN ('queued','running')",
                    (ctx.owner_id,),
                ).fetchone()
                if active:
                    return {"id": active["id"]}
                workspaces = conn.execute(
                    "SELECT id,title,personal FROM workspaces WHERE owner_id=? AND archived_at "
                    "IS NULL ORDER BY created_at,id",
                    (ctx.owner_id,),
                ).fetchall()
                allowed = {w["id"] for w in workspaces}
                selected = allowed if workspace_ids is None else set(workspace_ids)
                if not selected.issubset(allowed):
                    raise DomainError("not_found", "That workspace was not found.")
                scope = [dict(w) for w in workspaces if w["id"] in selected]
                run_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO "
                    "audit_runs(id,owner_id,study_session_id,state,version,scope_json,"
                    "rescan,cap_microusd,created_at,updated_at) "
                    "VALUES(?,?,?,'queued',?,?,?,?,?,?)",
                    (
                        run_id,
                        ctx.owner_id,
                        session,
                        AUDIT_VERSION,
                        json.dumps([{"id": w["id"]} for w in scope]),
                        int(rescan),
                        cap_microusd or 0,
                        now,
                        now,
                    ),
                )
                per_thread = []
                for thread in conn.execute(
                    "SELECT t.* FROM threads t JOIN workspaces w ON w.id=t.workspace_id WHERE "
                    "t.owner_id=? AND w.archived_at IS NULL ORDER BY t.created_at,t.id",
                    (ctx.owner_id,),
                ).fetchall():
                    if thread["workspace_id"] not in selected:
                        continue
                    conn.execute(
                        "INSERT OR IGNORE INTO audit_sources(thread_id,owner_id) VALUES(?,?)",
                        (thread["id"], ctx.owner_id),
                    )
                    generation = conn.execute(
                        "SELECT generation FROM audit_sources WHERE thread_id=?", (thread["id"],)
                    ).fetchone()[0]
                    turns = conn.execute(
                        "SELECT t.id,MIN(m.ordinal) AS ordinal,SUM(LENGTH(m.text)) AS chars "
                        "FROM turns t JOIN messages m ON "
                        "m.turn_id=t.id LEFT JOIN audit_coverage c ON c.turn_id=t.id WHERE "
                        "t.thread_id=? AND t.owner_id=? AND t.state!='running' AND (? OR c.turn_id "
                        "IS NULL) GROUP BY t.id ORDER BY ordinal,t.id",
                        (thread["id"], ctx.owner_id, int(rescan)),
                    ).fetchall()
                    batches = []
                    batch = []
                    chars = 0
                    for turn in turns:
                        if batch and (
                            len(batch) >= TURNS_PER_UNIT or chars + turn["chars"] > UNIT_TEXT_CHARS
                        ):
                            batches.append((batch, thread, generation))
                            batch = []
                            chars = 0
                        batch.append(turn["id"])
                        chars += turn["chars"]
                    if batch:
                        batches.append((batch, thread, generation))
                    per_thread.append(batches)
                units = (
                    [
                        batch
                        for row in zip_longest(*per_thread)
                        for batch in row
                        if batch is not None
                    ]
                    if per_thread
                    else []
                )
                for position, (turns, thread, generation) in enumerate(units):
                    conn.execute(
                        "INSERT INTO "
                        "audit_units(id,owner_id,run_id,workspace_id,thread_id,generation,"
                        "position,turns_json,version) VALUES(?,?,?,?,?,?,?,?,?)",
                        (
                            uuid.uuid4().hex,
                            ctx.owner_id,
                            run_id,
                            thread["workspace_id"],
                            thread["id"],
                            generation,
                            position,
                            json.dumps(turns),
                            AUDIT_VERSION,
                        ),
                    )
                conn.execute(
                    "UPDATE audit_runs SET total_units=?,total_turns=? WHERE id=?",
                    (len(units), sum(len(b[0]) for b in units), run_id),
                )
                enqueue_next(conn, run_id, now)
                return {"id": run_id}

            saved = apply_once(conn, ctx, request_id, "audit.start", payload, mutation, self.clock)
            return self._json(conn, require_run(conn, ctx, saved["id"]))

    def _refresh(self, conn, ctx):
        for run in conn.execute(
            "SELECT * FROM audit_runs WHERE owner_id=? AND (state IN ('queued','running') "
            "OR (state='paused' AND reason='needs_reconciliation'))",
            (ctx.owner_id,),
        ).fetchall():
            pending = conn.execute(
                "SELECT u.*,j.state AS job_state,j.error_json,j.reservation_id "
                "FROM audit_units u LEFT JOIN "
                "jobs j ON j.id=u.job_id WHERE u.run_id=? AND u.state='pending' ORDER BY "
                "u.position LIMIT 1",
                (run["id"],),
            ).fetchone()
            if run["state"] == "paused":
                if not unresolved_paid_call(conn, ctx.owner_id, run["id"]):
                    reason = (
                        "ready_to_retry"
                        if pending and pending["reservation_id"]
                        else "provider_failed"
                    )
                    conn.execute(
                        "UPDATE audit_runs SET reason=?,updated_at=? WHERE id=?",
                        (reason, stamp(self.clock.now()), run["id"]),
                    )
                continue
            if pending is None:
                enqueue_next(conn, run["id"], stamp(self.clock.now()))
            elif (
                pending["job_state"] in ("failed", "needs_reconciliation", "cancelled")
                or pending["job_state"] is None
            ):
                reason = (
                    "needs_reconciliation"
                    if unresolved_paid_call(conn, ctx.owner_id, run["id"])
                    else ("ready_to_retry" if pending["reservation_id"] else "provider_failed")
                )
                conn.execute(
                    "UPDATE audit_runs SET state='paused',reason=?,updated_at=? WHERE id=?",
                    (reason, stamp(self.clock.now()), run["id"]),
                )

    def list_runs(self, ctx):
        with self.db.write() as conn:
            self._refresh(conn, ctx)
            return [
                self._json(conn, row)
                for row in conn.execute(
                    "SELECT * FROM audit_runs WHERE owner_id=? ORDER BY created_at DESC,rowid "
                    "DESC LIMIT 30",
                    (ctx.owner_id,),
                ).fetchall()
            ]

    def get(self, ctx, run_id):
        with self.db.write() as conn:
            self._refresh(conn, ctx)
            return self._json(conn, require_run(conn, ctx, run_id))

    def _json(self, conn, row):
        done = conn.execute(
            "SELECT COUNT(*) FROM audit_units WHERE run_id=? AND state='done'", (row["id"],)
        ).fetchone()[0]
        counts = {
            bucket: conn.execute(
                "SELECT COUNT(*) FROM audit_findings WHERE run_id=? AND bucket=?",
                (row["id"], bucket),
            ).fetchone()[0]
            for bucket in ("personal", "app")
        }
        costs = conn.execute(
            "SELECT COALESCE(SUM(b.charged_microusd),0) AS "
            "charged,COALESCE(SUM(b.actual_microusd),0) AS actual,COUNT(*) AS "
            "calls,SUM(CASE WHEN b.actual_microusd IS NULL AND b.state!='released' "
            "THEN 1 ELSE 0 END) AS "
            "unknown FROM audit_charges a JOIN budget_reservations b ON "
            "b.id=a.reservation_id WHERE a.run_id=?",
            (row["id"],),
        ).fetchone()
        scopes = []
        for saved in json.loads(row["scope_json"]):
            workspace = conn.execute(
                "SELECT id,title,personal FROM workspaces WHERE id=? AND owner_id=? "
                "AND archived_at IS NULL",
                (saved["id"], row["owner_id"]),
            ).fetchone()
            if workspace:
                scopes.append(dict(workspace))
        gaps = conn.execute(
            "SELECT COUNT(*) FROM audit_units WHERE run_id=? AND state='gap'", (row["id"],)
        ).fetchone()[0]
        reason = row["reason"]
        summary = (
            "Nothing new to review."
            if row["total_units"] == 0
            else (
                f"Reviewed {done} of {row['total_units']} batches. "
                f"{counts['personal']} personal and {counts['app']} app feedback occurrences."
            )
        )
        if gaps:
            summary += f" {gaps} oversized batches remain unreviewed."
        return {
            "id": row["id"],
            "state": row["state"],
            "version": row["version"],
            "scope": scopes,
            "rescan": bool(row["rescan"]),
            "cap_microusd": row["cap_microusd"],
            "charged_microusd": costs["charged"],
            "actual_microusd": None if costs["unknown"] else costs["actual"],
            "reason": reason,
            "coverage_gaps": gaps,
            "total_units": row["total_units"],
            "done_units": done,
            "total_turns": row["total_turns"],
            "counts": counts,
            "summary": summary,
            "created_at": row["created_at"],
            "read": bool(row["read_at"]),
        }

    def publish(self, conn, unit_id, findings):
        unit = conn.execute("SELECT * FROM audit_units WHERE id=?", (unit_id,)).fetchone()
        if unit is None:
            raise DomainError("stale_input", "The conversation changed or was removed.")
        run = conn.execute("SELECT * FROM audit_runs WHERE id=?", (unit["run_id"],)).fetchone()
        if run["state"] not in ACTIVE:
            raise DomainError("cancelled", "This audit is no longer running.")
        if unit["state"] == "done":
            return
        if not valid_unit(conn, unit):
            raise DomainError(
                "stale_input", "The conversation changed while it was being reviewed."
            )
        now = stamp(self.clock.now())
        turns = json.loads(unit["turns_json"])
        # Reinterpretation replaces only the new units, not overlap from prior batches.
        marks = ",".join("?" for _ in turns)
        related_groups = {
            r["id"]: r["group_key"]
            for r in conn.execute(
                "SELECT id,group_key FROM audit_findings WHERE owner_id=? AND workspace_id=?",
                (unit["owner_id"], unit["workspace_id"]),
            )
        }
        conn.execute(
            f"DELETE FROM audit_findings WHERE anchor_id IN (SELECT id FROM messages "
            f"WHERE turn_id IN ({marks}))",
            turns,
        )
        for data in findings:
            data = {**data, "extraction_version": unit["version"]}
            anchor = conn.execute(
                "SELECT * FROM messages WHERE id=? AND owner_id=? AND thread_id=?",
                (data["anchor_id"], unit["owner_id"], unit["thread_id"]),
            ).fetchone()
            if anchor is None or anchor["turn_id"] not in turns:
                raise DomainError(
                    "invalid_output", "Feedback must be anchored in newly reviewed messages."
                )
            group_key = digest([data["bucket"], data["title"].strip().casefold(), data["scope"]])
            if data.get("related_id"):
                group_key = related_groups.get(data["related_id"], group_key)
            finding_id = digest([unit["owner_id"], data["anchor_id"], data["bucket"]])
            conn.execute(
                "INSERT INTO "
                "audit_findings(id,owner_id,workspace_id,thread_id,run_id,anchor_i"
                "d,bucket,group_key,data_json,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "data_json=excluded.data_json,updated_at=excluded.updated_at",
                (
                    finding_id,
                    unit["owner_id"],
                    unit["workspace_id"],
                    unit["thread_id"],
                    unit["run_id"],
                    data["anchor_id"],
                    data["bucket"],
                    group_key,
                    json.dumps(data),
                    now,
                    now,
                ),
            )
        for tid in turns:
            conn.execute(
                "INSERT INTO "
                "audit_coverage(owner_id,workspace_id,thread_id,turn_id,generation"
                ",version,completed_at) VALUES(?,?,?,?,?,?,?) ON "
                "CONFLICT(turn_id) DO UPDATE SET "
                "generation=excluded.generation,version=excluded.version,completed"
                "_at=excluded.completed_at",
                (
                    unit["owner_id"],
                    unit["workspace_id"],
                    unit["thread_id"],
                    tid,
                    unit["generation"],
                    unit["version"],
                    now,
                ),
            )
        conn.execute("UPDATE audit_units SET state='done' WHERE id=?", (unit_id,))
        enqueue_next(conn, unit["run_id"], now)

    def findings(self, ctx, run_id, workspace_id):
        with self.db.read() as conn:
            run = require_run(conn, ctx, run_id)
            scope = {w["id"] for w in json.loads(run["scope_json"])}
            live = conn.execute(
                "SELECT personal,title FROM workspaces WHERE id=? AND owner_id=? AND "
                "archived_at IS NULL",
                (workspace_id, ctx.owner_id),
            ).fetchone()
            if workspace_id not in scope or live is None:
                raise DomainError("not_found", "That audit workspace was not found.")
            rows = conn.execute(
                "SELECT f.* FROM audit_findings f JOIN workspaces w ON w.id=f.workspace_id "
                "WHERE f.owner_id=? AND f.workspace_id=? AND w.archived_at IS NULL ORDER BY "
                "f.created_at,f.rowid",
                (ctx.owner_id, workspace_id),
            ).fetchall()
            grouped = defaultdict(list)
            for row in rows:
                grouped[(row["bucket"], row["group_key"])].append(row)
            preference_thread = conn.execute(
                "SELECT id FROM threads WHERE owner_id=? AND workspace_id=? "
                "AND role IN ('study','tutor','coach','thinking_partner') "
                "ORDER BY created_at,id LIMIT 1",
                (ctx.owner_id, workspace_id),
            ).fetchone()
            result = []
            for (bucket, key), members in grouped.items():
                last = members[-1]
                state = conn.execute(
                    "SELECT state,anchors_json FROM audit_reviews WHERE owner_id=? "
                    "AND workspace_id=? AND "
                    "group_key=? AND bucket=?",
                    (ctx.owner_id, workspace_id, key, bucket),
                ).fetchone()
                data = json.loads(last["data_json"])
                evidence = []
                for member in members:
                    for ref in json.loads(member["data_json"])["evidence"]:
                        # Never return evidence whose source has since disappeared.
                        if conn.execute(
                            "SELECT 1 FROM messages WHERE id=? AND thread_id=? AND owner_id=?",
                            (ref["message_id"], member["thread_id"], ctx.owner_id),
                        ).fetchone():
                            evidence.append({**ref, "thread_id": member["thread_id"]})
                result.append(
                    {
                        **data,
                        "id": last["id"],
                        "workspace_id": workspace_id,
                        "personal_space": bool(live["personal"]),
                        "preference_thread_id": preference_thread["id"]
                        if preference_thread
                        else None,
                        "thread_id": last["thread_id"],
                        "occurrences": sum(
                            json.loads(m["data_json"])["kind"] != "recovery" for m in members
                        ),
                        "evidence": evidence,
                        "review_state": state["state"] if state else "proposed",
                        "new_evidence": bool(
                            state
                            and any(
                                member["id"] not in json.loads(state["anchors_json"])
                                for member in members
                            )
                        ),
                        "version": data.get("extraction_version", run["version"]),
                    }
                )
            return result

    def review(self, ctx, finding_id, state, request_id):
        if state not in ("proposed", "accepted", "dismissed", "resolved"):
            raise DomainError("invalid", "Choose a valid feedback review state.")
        with self.db.write() as conn:

            def mutation(conn):
                row = conn.execute(
                    "SELECT * FROM audit_findings WHERE id=? AND owner_id=?",
                    (finding_id, ctx.owner_id),
                ).fetchone()
                if row is None:
                    raise DomainError("not_found", "That feedback was not found.")
                anchors = [
                    r["id"]
                    for r in conn.execute(
                        "SELECT id FROM audit_findings WHERE owner_id=? AND workspace_id=? "
                        "AND group_key=? AND bucket=?",
                        (ctx.owner_id, row["workspace_id"], row["group_key"], row["bucket"]),
                    )
                ]
                conn.execute(
                    "INSERT INTO audit_reviews "
                    "(owner_id,workspace_id,group_key,bucket,state,anchors_json) "
                    "VALUES(?,?,?,?,?,?) ON CONFLICT(owner_id,workspace_id,group_key,bucket) "
                    "DO UPDATE SET state=excluded.state,anchors_json=excluded.anchors_json",
                    (
                        ctx.owner_id,
                        row["workspace_id"],
                        row["group_key"],
                        row["bucket"],
                        state,
                        json.dumps(anchors),
                    ),
                )
                return {"id": finding_id, "state": state}

            return apply_once(
                conn,
                ctx,
                request_id,
                "audit.review",
                {"id": finding_id, "state": state},
                mutation,
                self.clock,
            )

    def resume(self, ctx, run_id, request_id, *, cap_microusd=None):
        if cap_microusd is not None and (type(cap_microusd) is not int or cap_microusd < 1):
            raise DomainError("invalid", "Enter a positive additional allowance.")
        session = StudySessions(self.db, self.clock).current(ctx)
        with self.db.write() as conn:

            def mutation(conn):
                self._refresh(conn, ctx)
                run = require_run(conn, ctx, run_id)
                if run["state"] != "paused":
                    raise DomainError("conflict", "Only a paused audit can resume.")
                if unresolved_paid_call(conn, ctx.owner_id):
                    raise DomainError(
                        "needs_reconciliation",
                        "Check the previous model call before authorizing another audit.",
                    )
                if conn.execute(
                    "SELECT 1 FROM audit_runs WHERE owner_id=? AND state IN ('queued','running')",
                    (ctx.owner_id,),
                ).fetchone():
                    raise DomainError("conflict", "Another audit is already running.")
                job = conn.execute(
                    "SELECT j.* FROM audit_units u JOIN jobs j ON j.id=u.job_id WHERE "
                    "u.run_id=? AND u.state='pending' ORDER BY u.position LIMIT 1",
                    (run_id,),
                ).fetchone()
                if job and job["state"] in ("queued", "running"):
                    raise DomainError(
                        "conflict", "The previous batch is still finishing. Check again shortly."
                    )
                if run["reason"] == "run_cap" and not cap_microusd:
                    raise DomainError("invalid", "Choose an additional allowance to continue.")
                # A source edit invalidates whole-thread derived state. Do not relabel a
                # stale snapshot as current: start a new run to capture the changed text.
                for unit in conn.execute(
                    "SELECT * FROM audit_units WHERE run_id=? AND state='pending'", (run_id,)
                ).fetchall():
                    if not valid_unit(conn, unit):
                        raise DomainError(
                            "stale_input",
                            "The source changed. Start a new audit for the current conversations.",
                        )
                now = stamp(self.clock.now())
                conn.execute(
                    "UPDATE audit_runs SET "
                    "state='queued',reason='',cap_microusd=cap_microusd+?,study_sessio"
                    "n_id=?,read_at=NULL,updated_at=? WHERE id=?",
                    (cap_microusd or 0, session, now, run_id),
                )
                enqueue_next(conn, run_id, now)
                return {"id": run_id}

            saved = apply_once(
                conn,
                ctx,
                request_id,
                "audit.resume",
                {"id": run_id, "cap": cap_microusd},
                mutation,
                self.clock,
            )
            return self._json(conn, require_run(conn, ctx, saved["id"]))

    def cancel(self, ctx, run_id, request_id):
        with self.db.write() as conn:

            def mutation(conn):
                run = require_run(conn, ctx, run_id)
                if run["state"] not in ("completed", "cancelled"):
                    now = stamp(self.clock.now())
                    conn.execute(
                        "UPDATE audit_runs SET state='cancelled',updated_at=? WHERE id=?",
                        (now, run_id),
                    )
                    conn.execute(
                        "UPDATE jobs SET state='cancelled',updated_at=? WHERE id IN (SELECT job_id "
                        "FROM audit_units WHERE run_id=?) AND state IN ('queued','running')",
                        (now, run_id),
                    )
                return {"id": run_id}

            apply_once(conn, ctx, request_id, "audit.cancel", {"id": run_id}, mutation, self.clock)
            return self._json(conn, require_run(conn, ctx, run_id))

    def mark_read(self, ctx, run_id, request_id):
        with self.db.write() as conn:

            def mutation(conn):
                require_run(conn, ctx, run_id)
                conn.execute(
                    "UPDATE audit_runs SET read_at=? WHERE id=?", (stamp(self.clock.now()), run_id)
                )
                return {"id": run_id}

            return apply_once(
                conn, ctx, request_id, "audit.read", {"id": run_id}, mutation, self.clock
            )
