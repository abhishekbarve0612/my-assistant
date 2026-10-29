"""One search over everything he has (memory research R21).

Search used to be one helper per store: sources and notes (retrieval), past chats
(agent/everyday.find_in_conversations), memories (continuity/recall). `search_all` asks each
with the same question, under the same scope rules (personal (Me) records only where they are
allowed), and returns them grouped, so a "search everything" box and the assistant see one
answer. The question's time phrase ("last week") narrows the conversation and session parts.
"""

from __future__ import annotations

from assistant.core.contracts import DomainError, OwnerContext


def search_all(
    services,
    ctx: OwnerContext,
    workspace_id: str,
    query: str,
    *,
    personal: bool = False,
    limit: int = 6,
) -> dict:
    from assistant.agent.everyday import find_in_conversations, find_sessions
    from assistant.continuity import recall
    from assistant.continuity.scope import owner_today
    from assistant.continuity.when import date_range
    from assistant.retrieval import embeddings

    db = services.workspaces.db
    with db.read() as conn:
        today = owner_today(conn, ctx, services.workspaces.clock)
        memories = recall.recall(
            conn, ctx, workspace_id, personal, today, query,
            clock=services.workspaces.clock, exclude=set(), embedder=embeddings.current(),
        )  # fmt: skip
    span = date_range(query, today)
    words = span.rest if span else query
    since, until = (span.since, span.until) if span else (None, None)
    material = []
    if words.strip():
        try:
            material = [h.to_json() for h in services.retrieval.search(ctx, workspace_id, words,
                                                                        limit)]  # fmt: skip
        except DomainError:
            material = []
    return {
        "material": material,
        "memories": [
            {"id": m["id"], "kind": m["kind"], "text": m["text"], "as_of": m["as_of"]}
            for m in memories
        ],
        "sessions": find_sessions(
            services, ctx, words, personal, since=since, until=until, limit=limit
        ),
        "messages": find_in_conversations(
            services, ctx, words, personal, None, since=since, until=until
        )[:limit],
        "dates": {"from": since.isoformat(), "to": until.isoformat()} if span else None,
    }
