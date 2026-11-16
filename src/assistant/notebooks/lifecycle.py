"""Notebook erasure complements foreign keys for drafts created before Library nodes."""


def erase_pages_in(conn, ctx, page_ids):
    for page_id in page_ids:
        conn.execute(
            "DELETE FROM notebook_drafts WHERE page_id=? AND owner_id=?", (page_id, ctx.owner_id)
        )
        conn.execute(
            "DELETE FROM notebook_checkpoints WHERE page_id=? AND owner_id=?",
            (page_id, ctx.owner_id),
        )


def invalidate_source_results_in(conn, ctx, source_id):
    import json

    for row in conn.execute(
        "SELECT id,source_manifest_json FROM notebook_assistance WHERE owner_id=?", (ctx.owner_id,)
    ).fetchall():
        if source_id in json.loads(row["source_manifest_json"]):
            conn.execute(
                "UPDATE notebook_assistance SET result_blob_digest=NULL,"
                "state='unavailable' WHERE id=?",
                (row["id"],),
            )
            conn.execute(
                "UPDATE jobs SET result_json=NULL,error_json=NULL WHERE id=? AND owner_id=?",
                (row["id"], ctx.owner_id),
            )


KEEP_CHECKPOINTS = 20
CHECKPOINT_GRACE_DAYS = 2


def prune_checkpoints(db, now, keep=KEEP_CHECKPOINTS, grace_days=CHECKPOINT_GRACE_DAYS) -> int:
    """Drop old draft checkpoints so long writing sessions don't grow history without end.

    Typing checkpoints every few seconds, so an hour of writing can leave hundreds of full
    copies of a page. Committed Library revisions are the lasting history; checkpoints only
    protect writing that was not yet committed. Per page this keeps the active draft's
    checkpoint, the newest `keep` checkpoints, and everything younger than `grace_days`
    (so an uncertain save or commit from another device can still be replayed). Blob files
    left unreferenced are removed later by the orphan-blob sweep.
    """
    from datetime import timedelta

    cutoff = (now - timedelta(days=grace_days)).isoformat()
    with db.write() as conn:
        cur = conn.execute(
            "DELETE FROM notebook_checkpoints WHERE id IN ("
            " SELECT id FROM (SELECT c.id, c.created_at, ROW_NUMBER() OVER ("
            "   PARTITION BY c.page_id ORDER BY c.revision DESC) AS rank"
            "  FROM notebook_checkpoints c) ranked"
            " WHERE ranked.rank > ? AND ranked.created_at < ?"
            " AND ranked.id NOT IN (SELECT checkpoint_id FROM notebook_drafts))",
            (keep, cutoff),
        )
        return cur.rowcount
