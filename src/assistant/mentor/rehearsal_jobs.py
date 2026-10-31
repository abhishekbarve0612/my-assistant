"""Explicit feedback on a finished simulation through existing policy/accounting jobs."""

import json

from assistant.agent.jobs import call_policy
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, register
from assistant.mentor.rehearsal_feedback import problems

KIND = "mentor.rehearsal_debrief"


def transcript(conn, owner_id, rehearsal_id):
    return conn.execute(
        "SELECT m.id,m.text,a.text AS counterpart FROM communication_rehearsal_turns rt"
        " JOIN messages m ON m.id=rt.user_message_id AND m.owner_id=rt.owner_id"
        " AND m.turn_id=rt.turn_id AND m.role='user'"
        " LEFT JOIN messages a ON a.id=rt.assistant_message_id AND a.owner_id=rt.owner_id"
        " WHERE rt.rehearsal_id=? AND rt.owner_id=? ORDER BY rt.rowid",
        (rehearsal_id, owner_id),
    ).fetchall()


def row_for(conn, job):
    return conn.execute(
        "SELECT r.* FROM communication_rehearsals r JOIN workspaces w ON w.id=r.workspace_id"
        " WHERE r.id=? AND r.owner_id=? AND w.owner_id=? AND w.personal=1"
        " AND w.archived_at IS NULL",
        (job.payload["rehearsal_id"], job.owner_id, job.owner_id),
    ).fetchone()


def revision(job):
    def current(conn):
        row = row_for(conn, job)
        return str(row["revision"]) if row else None

    return current


async def run(job, runtime):
    with runtime.service.db.read() as conn:
        row = row_for(conn, job)
        if row is None or str(row["revision"]) != job.input_revision:
            return {"unavailable": "This rehearsal changed."}
        rows = transcript(conn, job.owner_id, row["id"])
        # Bounded excerpt inputs; retained transcript remains untouched. Only owner
        # messages in this explicit simulation are eligible evidence, never memories.
        messages = {r["id"]: r["text"][:2000] for r in rows[-6:]}
        dialogue = [
            {
                "message_id": r["id"],
                "owner": messages[r["id"]],
                "fictional_counterpart": (r["counterpart"] or "")[:1500],
            }
            for r in rows[-6:]
        ]
        mode = row["support_mode"]
        reference = json.dumps(
            {
                "situation": row["situation"],
                "desired_behavior": row["desired_behavior"],
                "support_mode": mode,
                "simulation_transcript": dialogue,
            },
            ensure_ascii=False,
        )
    try:
        result = await call_policy(
            job,
            runtime,
            "rehearsal_debrief",
            reference,
            inputs={"messages": messages, "support_mode": mode},
        )
        if result is None:
            return {"unavailable": "No AI feedback model is configured. Your transcript is saved."}
        errors = problems(result.data, {"messages": messages, "support_mode": mode})
        if errors:
            return {"unavailable": "Feedback could not be grounded in your actual words."}
        return {"feedback": result.data}
    except DomainError as exc:
        return {"unavailable": exc.message}


def publish(job, result):
    def save(conn):
        row = row_for(conn, job)
        if row is None:
            return
        data = result.get("feedback")
        inputs = {
            "messages": {r["id"]: r["text"] for r in transcript(conn, job.owner_id, row["id"])},
            "support_mode": row["support_mode"],
        }
        if data and not problems(data, inputs) and data["status"] == "ready":
            debrief = {
                **data,
                "simulation": True,
                "reason": "AI coaching observation about this simulation.",
                "alternative": data["alternative"] or None,
                "experiment": data["experiment"] or None,
            }
        else:
            debrief = {
                "status": "unavailable",
                "simulation": True,
                "reason": result.get("unavailable")
                or (data or {}).get("reason")
                or "The quoted owner message is no longer available.",
                "message_id": None,
                "quote": None,
                "observation": None,
                "alternative": None,
                "experiment": None,
            }
        conn.execute(
            "UPDATE communication_rehearsals SET debrief_json=?,updated_at=? WHERE id=?",
            (json.dumps(debrief), job.updated_at, row["id"]),
        )

    return save


register(KIND, Handler(run=run, publish=publish, revision_of=revision))
