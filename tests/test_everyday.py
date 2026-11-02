"""Everyday tools, the owner's day in context, memory proposals, tool notes in history, and
topic-only prefetch (agent quality review, 2026-10-23)."""

from datetime import UTC, datetime

import pytest

from assistant.agent.context import prefetch_words
from assistant.agent.everyday import find_in_conversations, render_today, today_snapshot
from assistant.agent.tools import ToolCall
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.core.contracts import DomainError, OwnerContext

NOW = datetime(2026, 10, 23, 6, 0, tzinfo=UTC)  # 11:30 in Kolkata


@pytest.fixture
def app(tmp_path):
    clock = FrozenClock(NOW)
    return create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    owner = services.identity.ensure_local_owner()
    ctx = OwnerContext(owner_id=owner, auth_session_id="test")
    services.settings.update(ctx, {"timezone": "Asia/Kolkata"}, "tz")
    return ctx


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "Java", "w1")["id"]


def run(services, ctx, workspace, name, arguments, role="study", call_id="c1", said=None):
    """Run a tool; `said` is (thread_id, message_id) of his message the call answers."""
    registry = services.conversations.runner.registry
    import asyncio

    thread_id, message_id = said or (None, None)
    return asyncio.run(registry.execute(
        ctx, workspace, call_id, name, arguments, role=role, thread_id=thread_id,
        message_id=message_id,
    ))  # fmt: skip


def say(services, ctx, workspace, text, role="study"):
    """His message in a new thread of `workspace`: (thread_id, message_id)."""
    import uuid

    thread = services.workspaces.create_thread(ctx, workspace, "Chat", role, uuid.uuid4().hex)
    turn, message = uuid.uuid4().hex, uuid.uuid4().hex
    now = services.workspaces.clock.now().isoformat()
    with services.workspaces.db.write() as conn:
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " user_message_id, created_at) VALUES (?, ?, ?, ?, ?, ?, 'completed', ?, ?)",
            (turn, ctx.owner_id, thread["id"], workspace, turn, role, message, now),
        )
        conn.execute(
            "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text, state,"
            " created_at) VALUES (?, ?, ?, ?, 0, 'user', ?, 'complete', ?)",
            (message, ctx.owner_id, thread["id"], turn, text, now),
        )
    return thread["id"], message


def test_set_reminder_makes_an_accepted_todo_with_a_due_time(services, ctx, workspace):
    out = run(services, ctx, workspace, "set_reminder", {"title": "Revise BFS", "time": "19:00"})
    assert out["ok"], out
    action = services.coaching.get_action(ctx, out["result"]["id"])
    assert action["state"] == "accepted" and action["created_by"] == "assistant"
    assert action["due_at"].startswith("2026-10-23T13:30")  # 19:00 in Kolkata
    assert "Fri 23 Oct, 19:00" == out["result"]["at"]


def test_set_reminder_refuses_a_time_that_passed_and_flags_quiet_hours(services, ctx, workspace):
    past = run(services, ctx, workspace, "set_reminder", {"title": "x", "time": "09:00"})
    assert not past["ok"] and past["error"]["code"] == "in_the_past"
    late = run(
        services,
        ctx,
        workspace,
        "set_reminder",
        {"title": "Sleep", "day": "tomorrow", "time": "23:30"},
        call_id="c2",
    )
    assert late["ok"] and "quiet hours" in late["result"]["note"]


def test_memory_is_proposed_then_remembered_once_confirmed(services, ctx, workspace):
    out = run(
        services,
        ctx,
        workspace,
        "propose_memory",
        {"kind": "preference", "text": "Prefers Java examples.", "basis": "inferred"},
    )
    assert out["ok"] and out["result"]["state"] == "proposed"
    assert services.memory.list(ctx) == []
    again = run(
        services,
        ctx,
        workspace,
        "propose_memory",
        {"kind": "preference", "text": "prefers java examples", "basis": "inferred"},
        call_id="c2",
    )
    assert again["result"]["state"] == "already_proposal"
    proposal = out["result"]["id"]
    accepted = run(
        services,
        ctx,
        workspace,
        "accept_suggestion",
        {"kind": "memory", "id": proposal},
        call_id="c3",
    )
    assert accepted["ok"], accepted
    assert [m["text"] for m in services.memory.list(ctx)] == ["Prefers Java examples."]
    with pytest.raises(DomainError):
        services.memory.dismiss_proposal(ctx, proposal)


def test_a_mentor_memory_is_personal_and_stays_out_of_study(services, ctx, workspace):
    me = services.workspaces.personal_space(ctx, "me")["workspace_id"]
    out = run(
        services, ctx, me, "propose_memory",
        {"kind": "fact", "text": "Gym on Mondays.", "basis": "stated"}, "mentor",
    )  # fmt: skip
    assert services.memory.proposals(ctx)[0]["personal"] is True
    study = run(
        services,
        ctx,
        workspace,
        "accept_suggestion",
        {"kind": "memory", "id": out["result"]["id"]},
        call_id="c2",
    )
    assert not study["ok"]


def test_what_he_stated_is_saved_and_can_be_updated_recalled_and_forgotten(
    services, ctx, workspace
):
    # "Stated" without his own words behind it is only a proposal.
    unsaid = run(
        services, ctx, workspace, "propose_memory",
        {"kind": "fact", "text": "Interview with Acme on 3 Nov.", "basis": "stated"},
        call_id="c0",
    )  # fmt: skip
    assert unsaid["result"]["state"] == "proposed"
    services.memory.dismiss_proposal(ctx, unsaid["result"]["id"])
    said = say(services, ctx, workspace, "My interview with Acme is on 3 Nov.")
    saved = run(
        services, ctx, workspace, "propose_memory",
        {"kind": "fact", "text": "Interview with Acme on 3 Nov.", "basis": "stated",
         "event_on": "2026-11-03"},
        said=said,
    )  # fmt: skip
    assert saved["result"]["state"] == "saved"
    assert services.memory.get(ctx, saved["result"]["id"])["basis"] == "owner_statement"
    memory_id = saved["result"]["id"]
    query = {"query": "acme interview"}
    seen = run(services, ctx, workspace, "recall_memories", query, call_id="c2")
    assert seen["result"]["memories"][0]["id"] == memory_id
    assert "3 Nov 2026" in seen["result"]["memories"][0]["text"]
    moved = run(
        services, ctx, workspace, "update_memory",
        {"id": memory_id, "text": "Interview with Acme on 5 Nov.", "event_on": "2026-11-05"},
        call_id="c3", said=say(services, ctx, workspace, "The Acme interview moved to 5 Nov."),
    )  # fmt: skip
    assert moved["result"]["state"] == "updated"
    assert [m["text"] for m in services.memory.list(ctx)] == ["Interview with Acme on 5 Nov."]
    run(services, ctx, workspace, "forget_memory", {"id": moved["result"]["id"]}, call_id="c4")
    assert services.memory.list(ctx) == []
    # A Me memory is not reachable from a study thread.
    hidden = services.memory.remember(ctx, "note", "Gym on Mondays.", [], "m", personal=True)
    refused = run(services, ctx, workspace, "forget_memory", {"id": hidden["id"]}, call_id="c5")
    assert not refused["ok"]


def test_a_yes_accepts_a_suggestion_only_in_its_own_workspace(services, ctx, workspace):
    from assistant.coaching.models import ActionDraft

    goal = services.coaching.create_goal(ctx, workspace, "Java", False, "g")["id"]
    draft = ActionDraft("suggestion", goal, "Review BFS", "why", 20, "done", None, None)
    action = services.coaching.propose(ctx, workspace, draft, "a1")
    other = services.workspaces.create(ctx, "Other", "w2")["id"]
    refused = run(services, ctx, other, "accept_suggestion", {"kind": "action", "id": action["id"]})
    assert not refused["ok"]
    done = run(
        services,
        ctx,
        workspace,
        "accept_suggestion",
        {"kind": "action", "id": action["id"]},
        call_id="c2",
    )
    assert done["ok"] and done["result"]["state"] == "accepted"


def test_reflections_are_kept_only_in_me(services, ctx, workspace):
    refused = run(services, ctx, workspace, "save_reflection", {"text": "Long day"}, "mentor")
    assert not refused["ok"] and refused["error"]["code"] == "not_here"
    me = services.workspaces.personal_space(ctx, "me")["workspace_id"]
    kept = run(services, ctx, me, "save_reflection", {"text": "Long day"}, "mentor", "c2")
    assert kept["ok"] and services.mentor.reflections(ctx)[0].summary == "Long day"


def test_today_shows_open_work_and_how_he_feels_only_in_me(services, ctx, workspace):
    from assistant.coaching.models import ActionDraft

    todo = ActionDraft("todo", None, "Finish BFS notes", "", 0, "", None, None)
    services.coaching.create(ctx, workspace, todo, "t1")
    services.mentor.report(ctx, "tired", None, "slept badly", "s1")
    study = render_today(today_snapshot(services, ctx, workspace, personal=False))
    assert "Finish BFS notes" in study and "tired" not in study
    me = services.workspaces.personal_space(ctx, "me")["workspace_id"]
    mentor = render_today(today_snapshot(services, ctx, me, personal=True))
    assert "tired (slept badly)" in mentor


def test_conversations_are_searched_by_topic_and_me_stays_private(services, ctx, workspace):
    me = services.workspaces.personal_space(ctx, "me")["workspace_id"]
    threads = {
        "t-study": (workspace, "Kafka partitions keep order per key."),
        "t-me": (me, "Kafka of my feelings"),
    }
    with services.workspaces.db.write() as conn:
        for thread, (space, text) in threads.items():
            conn.execute(
                "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
                " VALUES (?, ?, ?, ?, 'study', ?)",
                (thread, ctx.owner_id, space, thread, NOW.isoformat()),
            )
            conn.execute(
                "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role,"
                " state, user_message_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'study', 'completed', ?, ?)",
                (
                    f"turn-{thread}",
                    ctx.owner_id,
                    thread,
                    space,
                    thread,
                    f"m-{thread}",
                    NOW.isoformat(),
                ),
            )
            conn.execute(
                "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                " state, created_at) VALUES (?, ?, ?, ?, 1, 'user', ?, 'complete', ?)",
                (f"m-{thread}", ctx.owner_id, thread, f"turn-{thread}", text, NOW.isoformat()),
            )
    hits = find_in_conversations(services, ctx, "what did we say about kafka?", False, None)
    assert [h["thread"] for h in hits] == ["t-study"]
    both = find_in_conversations(services, ctx, "kafka", True, None)
    assert {h["thread"] for h in both} == {"t-study", "t-me"}
    assert find_in_conversations(services, ctx, "what did we say", True, None) == []


def test_prefetch_uses_topic_words_and_borrows_the_last_question():
    assert prefetch_words("thanks, that helps!") == []
    assert prefetch_words("ok cool") == []
    assert prefetch_words("explain that again", "what is a kafka partition?") == [
        "kafka",
        "partition",
    ]
    assert prefetch_words("how do Java generics erase types?") == [
        "java",
        "generics",
        "erase",
        "types",
    ]


def test_settings_carry_the_owners_name(services, ctx):
    assert services.settings.get(ctx)["name"] == ""
    services.settings.update(ctx, {"name": " Abhishek "}, "n1")
    assert services.settings.get(ctx)["name"] == "Abhishek"
    with pytest.raises(DomainError):
        services.settings.update(ctx, {"name": "x" * 41}, "n2")


def test_tool_call_carries_the_role():
    call = ToolCall(OwnerContext(owner_id="o", auth_session_id="s"), "w", "c", role="mentor")
    assert call.role == "mentor"


def test_the_mentor_gets_to_know_him_in_conversation(services, ctx, workspace):
    me = services.workspaces.personal_space(ctx, "me")["workspace_id"]
    gaps = today_snapshot(services, ctx, me, personal=True)["about_me_gaps"]
    assert gaps[0] == "goals" and "routine" in gaps
    assert "About me has nothing yet on: goals" in render_today(
        today_snapshot(services, ctx, me, personal=True)
    )
    study = run(
        services,
        ctx,
        workspace,
        "propose_about_me",
        {"field": "goals", "value": '["Crack DSA rounds"]', "reason": "He said so."},
        "mentor",
    )
    assert not study["ok"]  # only in Me
    out = run(
        services,
        ctx,
        me,
        "propose_about_me",
        {"field": "goals", "value": '["Crack DSA rounds"]', "reason": "He said so."},
        "mentor",
        "c2",
    )
    assert out["ok"] and out["result"]["state"] == "proposed"
    snapshot = today_snapshot(services, ctx, me, personal=True)
    assert "goals" not in snapshot["about_me_gaps"]
    assert {"kind": "about_me", "id": out["result"]["id"], "title": "About me: goals"} in (
        snapshot["waiting_for_ok"]
    )
    assert services.profiles.get(ctx).goals == []  # nothing saved until he says yes
    yes = run(
        services,
        ctx,
        me,
        "accept_suggestion",
        {"kind": "about_me", "id": out["result"]["id"]},
        "mentor",
        "c3",
    )
    assert yes["ok"], yes
    assert services.profiles.get(ctx).goals == ["Crack DSA rounds"]


def test_past_conversations_are_found_by_meaning_too(services, ctx, workspace):
    from assistant.retrieval import embeddings
    from test_embeddings import ConceptEmbedder

    test_conversations_are_searched_by_topic_and_me_stays_private(services, ctx, workspace)
    query = "what did we say about the broker?"
    assert find_in_conversations(services, ctx, query, False, None) == []  # no shared words
    fake = ConceptEmbedder()
    embeddings.configure(fake)
    try:
        db, clock = services.workspaces.db, services.workspaces.clock
        assert embeddings.index_some(db, clock, fake) == 2
        hits = find_in_conversations(services, ctx, query, False, None)
        assert [h["thread"] for h in hits] == ["t-study"]  # Me stays out
        both = find_in_conversations(services, ctx, query, True, None)
        assert {h["thread"] for h in both} == {"t-study", "t-me"}
    finally:
        embeddings.configure(None)
