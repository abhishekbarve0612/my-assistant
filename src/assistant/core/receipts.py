"""Operation receipts: a request ID makes a mutation safe to retry.

The same request ID with the same payload returns the stored result without running the
mutation again; with a different payload it is a conflict. The receipt is written in the
caller's transaction, so it exists only if the mutation committed.
An exact {"deleted": true} result is a reserved erasure marker. Keep its payload hash,
but replay it as not_found instead of a successful resource with missing fields.
"""

import hashlib
import json
import sqlite3
from collections.abc import Callable

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext


def payload_hash(operation: str, payload: dict) -> str:
    canonical = json.dumps([operation, payload], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def apply_once(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    request_id: str,
    operation: str,
    payload: dict,
    mutation: Callable[[sqlite3.Connection], dict],
    clock: Clock,
) -> dict:
    if not request_id:
        raise DomainError("request_id_required", "A request ID is required for this change.")
    digest = payload_hash(operation, payload)
    row = conn.execute(
        "SELECT payload_hash, result_json FROM operation_receipts"
        " WHERE owner_id = ? AND request_id = ?",
        (ctx.owner_id, request_id),
    ).fetchone()
    if row is not None:
        if row["payload_hash"] != digest:
            raise DomainError(
                "request_id_conflict",
                "This request ID was already used for a different change.",
            )
        result = json.loads(row["result_json"])
        if result == {"deleted": True}:
            raise DomainError("not_found", "That saved item was removed.")
        return result
    result = mutation(conn)
    conn.execute(
        "INSERT INTO operation_receipts"
        " (owner_id, request_id, operation, payload_hash, result_json, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (ctx.owner_id, request_id, operation, digest, json.dumps(result), clock.now().isoformat()),
    )
    return result
