"""Reference checks and hooks other modules plug into.

A stored reference is a dict with at least `kind` and `id` (and usually `revision`). Only
the module that owns a kind can say whether such a reference still resolves, so modules
register a resolver for their kinds. A reference with no resolver is shown as unverified:
kept, but never turned into a live link.

The deterministic bookmark fallback also needs the workspace's open actions, which the
coaching module owns; it registers them through `register_open_actions`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from assistant.core.contracts import DomainError, OwnerContext

Resolver = Callable[[sqlite3.Connection, OwnerContext, dict], bool]
OpenActions = Callable[[sqlite3.Connection, OwnerContext, str], list[dict]]

MAX_REFS = 12
_RESOLVERS: dict[str, Resolver] = {}
_open_actions: OpenActions | None = None


def register(kind: str, resolver: Resolver) -> None:
    if kind in _RESOLVERS:
        raise ValueError(f"a resolver for {kind!r} is already registered")
    _RESOLVERS[kind] = resolver


def unregister(kind: str) -> None:
    _RESOLVERS.pop(kind, None)


def exists(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool | None:
    """True or False from the owning module, or None when no module vouches for the kind."""
    resolver = _RESOLVERS.get(ref["kind"])
    return None if resolver is None else bool(resolver(conn, ctx, ref))


def annotate(conn: sqlite3.Connection, ctx: OwnerContext, refs: list[dict]) -> list[dict]:
    statuses = {True: "available", False: "unavailable", None: "unverified"}
    return [{**ref, "status": statuses[exists(conn, ctx, ref)]} for ref in refs]


def clean(refs: list[dict]) -> list[dict]:
    """Validate references from a request or a model: kind and id strings, small values."""
    if not isinstance(refs, list) or len(refs) > MAX_REFS:
        raise DomainError("invalid", f"Give at most {MAX_REFS} references.")
    cleaned = []
    for ref in refs:
        if not isinstance(ref, dict):
            raise DomainError("invalid", "A reference must be an object.")
        kind, ref_id = ref.get("kind"), ref.get("id")
        if not (isinstance(kind, str) and isinstance(ref_id, str) and kind and ref_id):
            raise DomainError("invalid", "A reference needs a kind and an id.")
        keep = {k: v for k, v in ref.items() if k != "status"}
        for key, value in keep.items():
            if not isinstance(value, str | int | None) or len(str(value)) > 200:
                raise DomainError("invalid", f"Reference field {key} is not a short value.")
        cleaned.append(keep)
    return cleaned


def register_open_actions(provider: OpenActions | None) -> None:
    global _open_actions
    _open_actions = provider


def open_actions(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> list[dict]:
    return _open_actions(conn, ctx, workspace_id) if _open_actions is not None else []
