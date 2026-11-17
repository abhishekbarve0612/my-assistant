from assistant.agent.cited import cited_numbers, cited_refs

MATERIAL = [
    {"kind": "source", "source_id": "s1", "revision": "r1", "location_id": "s1#3",
     "title": "Spring docs", "heading": "Transaction propagation"},
    {"kind": "my_note", "source_id": "n1", "revision": "nr1", "location_id": "n1#1",
     "title": "My bean notes", "heading": "My bean notes"},
]


def test_only_numbers_shown_this_turn_count_in_first_use_order():
    assert cited_numbers("A [2] then B [1] and [2] again, not [3] or [0].", 2) == [2, 1]
    assert cited_numbers("No marks here.", 2) == []


def test_cited_numbers_become_links_to_the_exact_place():
    refs = cited_refs("REQUIRES_NEW suspends the outer one [1]. See my notes [2].", MATERIAL)
    assert refs == [
        {"n": 1, "kind": "source_location", "id": "s1", "revision": "r1",
         "location_id": "s1#3", "label": "Spring docs · Transaction propagation"},
        {"n": 2, "kind": "my_note", "id": "n1", "revision": "nr1",
         "location_id": "n1#1", "label": "My bean notes"},
    ]


def test_a_reply_keeps_the_places_it_cited_and_shows_them_with_the_message(tmp_path):
    from datetime import UTC, datetime

    from assistant.app import create_app
    from assistant.config import Settings
    from assistant.core.clock import FrozenClock
    from assistant.core.contracts import OwnerContext

    now = datetime(2026, 11, 17, 6, 0, tzinfo=UTC)
    services = create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=FrozenClock(now)
    ).state.services
    ctx = OwnerContext(owner_id=services.identity.ensure_local_owner(), auth_session_id="t")
    workspace = services.workspaces.create(ctx, "Spring Boot", "w1")["id"]
    thread = services.workspaces.create_thread(ctx, workspace, "Tx", "tutor", "t1")["id"]
    packer = services.conversations.context_layers
    packer.shown[(ctx.owner_id, thread)] = {"items": [], "sizes": {}, "dropped": [],
                                            "material": MATERIAL}  # fmt: skip
    reply = "The outer one keeps going [1]."
    with services.workspaces.db.write() as conn:
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " user_message_id, created_at) VALUES ('turn-1', ?, ?, ?, 'r1', 'tutor',"
            " 'completed', 'm0', ?)",
            (ctx.owner_id, thread, workspace, now.isoformat()),
        )
        conn.execute(
            "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text, state,"
            " created_at) VALUES ('reply-1', ?, ?, 'turn-1', 0, 'assistant', ?, 'complete', ?)",
            (ctx.owner_id, thread, reply, now.isoformat()),
        )
        turn = conn.execute("SELECT * FROM turns WHERE id = 'turn-1'").fetchone()
        for hook in services.conversations.after_reply:
            hook(conn, ctx, turn, "reply-1", reply)
    items = services.conversations.messages(ctx, thread)["items"]
    assert items[0]["sources"] == [
        {"n": 1, "kind": "source_location", "id": "s1", "revision": "r1",
         "location_id": "s1#3", "label": "Spring docs · Transaction propagation"},
    ]
