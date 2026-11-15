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
