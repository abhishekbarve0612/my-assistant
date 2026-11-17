"""Settle small background jobs left waiting for reconciliation (see BACKGROUND_KINDS)."""

MIGRATIONS = [
    (
        1510,
        "UPDATE jobs SET state = 'failed', lease_owner = NULL, lease_expires_at = NULL,"
        " updated_at = strftime('%Y-%m-%dT%H:%M:%S', 'now') || '.000000+00:00'"
        " WHERE state = 'needs_reconciliation' AND kind IN ('write_bookmark', 'word_week',"
        " 'retrieval.enrich', 'memory.pass', 'recall_proposals');",
    )
]
