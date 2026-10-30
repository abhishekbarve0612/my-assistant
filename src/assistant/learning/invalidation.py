"""Remove derived teaching content when its supporting material is erased."""

import json

from assistant.core.clock import stamp


def invalidate(conn, ctx, erased_ids, clock):
    rows = conn.execute(
        "SELECT * FROM learning_activity_runs WHERE owner_id = ?", (ctx.owner_id,)
    ).fetchall()
    for row in rows:
        spec = json.loads(row["spec_json"])
        if not any(ref.get("id") in erased_ids for ref in spec.get("source_refs", [])):
            continue
        placeholder = {
            "kind": "teach_back",
            "prompt": "This activity's supporting material was removed.",
            "solution": "Unavailable",
            "rubric": "No assessment is available.",
            "source_refs": [],
            "topic_id": row["topic_id"],
            "thread_id": row["thread_id"],
        }
        conn.execute(
            "UPDATE learning_activity_runs SET spec_json = ?, state = 'ended',"
            " revision = revision + 1, hints = 0, revealed = 0, feedback_id = NULL,"
            " outcome = NULL, review_state = 'unavailable', problem = ?, updated_at = ?"
            " WHERE id = ?",
            (
                json.dumps(placeholder),
                "Supporting material was removed.",
                stamp(clock.now()),
                row["id"],
            ),
        )
        conn.execute(
            "UPDATE attempt_contexts SET assessment = 'self_report', assistance = 'unknown',"
            " source_refs_json = '[]', feedback_id = NULL, outcome = NULL, reviewed = 0"
            " WHERE activity_run_id = ?",
            (row["id"],),
        )
        # Keep request hashes, but erase old result snapshots and prevent recreation.
        conn.execute(
            "UPDATE operation_receipts SET result_json = ? WHERE owner_id = ?"
            " AND operation IN ('activity.create', 'activity.act')"
            " AND json_extract(result_json, '$.id') = ?",
            (json.dumps({"deleted": True}), ctx.owner_id, row["id"]),
        )
