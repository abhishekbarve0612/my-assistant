"""The session memory pass (memory research R2) and the memory round's save policy (R3-R5)."""

import json
from datetime import timedelta

import pytest

from assistant import features  # noqa: F401 - registers the job handlers
from assistant.agent import jobs as agent_jobs
from assistant.continuity import consolidation, recall
from assistant.continuity.memory import MemoryService
from assistant.continuity.service import ContinuityService
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.usage.service import StudySessions
from model_fakes import DONE, GatedModel, set_budget, text, usage

# What he entered himself (companion C1: only the owner certifies his own statement).
OWN = {"origin": "owner", "basis": "owner_statement"}


@pytest.fixture(autouse=True)
def no_models():
    yield
    agent_jobs.configure({})


@pytest.fixture
def me_space(db, clock, owner):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, personal, created_at)"
            " VALUES ('me', ?, 'Me', 1, ?)",
            (owner.owner_id, clock.now().isoformat()),
        )
    return "me"


def talk(db, clock, owner, session, lines, workspace="workspace-a", thread="t1"):
    now = clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
            " VALUES (?, ?, ?, 'Chat', 'study', ?)",
            (thread, owner.owner_id, workspace, now),
        )
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " study_session_id, user_message_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'study', 'completed', ?, ?, ?)",
            (f"turn-{thread}", owner.owner_id, thread, workspace, f"r-{thread}", session,
             f"{thread}-m0", now),
        )  # fmt: skip
        for ordinal, (role, words) in enumerate(lines):
            conn.execute(
                "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                " state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'complete', ?)",
                (f"{thread}-m{ordinal}", owner.owner_id, thread, f"turn-{thread}", ordinal, role,
                 words, now),
            )  # fmt: skip


async def close_and_run(db, clock, owner):
    StudySessions(db, clock).close(owner)
    ContinuityService(db, clock).sweep(owner)
    jobs = JobService(db, clock)
    while await run_once(jobs, HANDLERS, "w1"):
        pass


def live_memory(db, clock, owner, *replies):
    set_budget(db, clock, owner)
    model = GatedModel(*[[text(json.dumps(r)), usage(500, 100), DONE] for r in replies], paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    return model


def passes(db):
    with db.read() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM memory_passes")]


def live_memories(db):
    with db.read() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM memory_records WHERE state = 'active' AND retired_at IS NULL"
                " ORDER BY created_at, rowid"
            )
        ]


def op(text_, op_="add", target="", basis="stated", kind="preference", **extra):
    return {"op": op_, "target_id": target, "kind": kind, "text": text_, "basis": basis,
            "about_others": False, "scope": "everywhere", "event_on": "", "valid_until": "",
            **extra}  # fmt: skip


def result(memories=(), follow_ups=(), done=(), title="Locks"):
    return {
        "memories": list(memories),
        "follow_ups": list(follow_ups),
        "follow_ups_done": list(done),
        "summary": {"title": title, "text": "Talked locks."},
    }


async def test_demo_pass_keeps_what_he_said_outright_once(db, clock, owner):
    session = StudySessions(db, clock).current(owner)
    ContinuityService(db, clock).note_use(owner, "workspace-a")
    talk(db, clock, owner, session, [
        ("user", "Remember that I write Java in IntelliJ."),
        ("assistant", "Noted."),
        ("user", "I prefer short code examples over long ones."),
    ])  # fmt: skip
    await close_and_run(db, clock, owner)
    texts = [(m["kind"], m["text"], m["origin"], m["basis"]) for m in live_memories(db)]
    assert texts == [
        ("note", "I write Java in IntelliJ", "auto", "owner_statement"),
        ("preference", "Prefers short code examples over long ones.", "auto", "owner_statement"),
    ]
    assert [p["origin"] for p in passes(db)] == ["rules"]
    with db.read() as conn:
        episode = conn.execute("SELECT * FROM episodes").fetchone()
    assert episode["level"] == "session" and episode["origin"] == "rules"
    assert "IntelliJ" in episode["summary"]
    # A second sweep and run change nothing.
    await close_and_run(db, clock, owner)
    assert len(live_memories(db)) == 2 and len(passes(db)) == 1


async def test_a_session_of_small_talk_is_skipped_without_a_call(db, clock, owner):
    model = live_memory(db, clock, owner)
    session = StudySessions(db, clock).current(owner)
    ContinuityService(db, clock).note_use(owner, "workspace-a")
    talk(
        db, clock, owner, session, [("user", "hi"), ("assistant", "Hello!"), ("user", "ok thanks")]
    )
    await close_and_run(db, clock, owner)
    assert [p["origin"] for p in passes(db)] == ["skipped"]
    assert not any("memory_pass" in str(r.system) for r in model.requests)


async def test_live_pass_adds_updates_retires_and_proposes(db, clock, owner):
    memory = MemoryService(db, clock)
    first, second = said(db, clock, owner, "My Acme interview is on 3 Nov.",
                         "I use Eclipse for Java.", thread="t0")  # fmt: skip
    old = memory.save_or_propose(owner, "fact", "Interview with Acme on 3 Nov.", "m1",
                                 stated=True, event_on="2026-11-03", **first)["memory"]
    gone = memory.save_or_propose(owner, "fact", "Uses Eclipse for Java.", "m2", stated=True,
                                  **second)["memory"]  # fmt: skip
    session = StudySessions(db, clock).current(owner)
    ContinuityService(db, clock).note_use(owner, "workspace-a")
    talk(db, clock, owner, session, [
        ("user", "The Acme interview moved to 5 Nov, and I switched to IntelliJ now."),
        ("assistant", "Got it."),
    ])  # fmt: skip
    reply = result([
        op("Interview with Acme on 5 Nov.", "update", old["id"], kind="fact",
           event_on="2026-11-05"),
        op("Uses Eclipse for Java.", "retire", gone["id"], kind="fact"),
        op("Seems to get anxious before interviews.", basis="inferred", kind="note"),
    ], follow_ups=[{"text": "How did the Acme interview go?", "due_on": "2026-11-05"}])  # fmt: skip
    bookmark = {"resolved": [], "difficulty": "", "next_step": "Prepare for Acme."}
    live_memory(db, clock, owner, bookmark, reply)
    await close_and_run(db, clock, owner)
    live = live_memories(db)
    assert [(m["text"], m["event_on"]) for m in live] == [
        ("Interview with Acme on 5 Nov.", "2026-11-05")
    ]
    history = memory.list(owner, None, history=True)
    replaced = next(m for m in history if m["id"] == old["id"])
    assert replaced["retired_at"] and replaced["replaced_by"] == live[0]["id"]
    # The inference waits for his OK.
    assert [p["text"] for p in memory.proposals(owner)] == [
        "Seems to get anxious before interviews."
    ]
    with db.read() as conn:
        follow = conn.execute("SELECT text, due_on, state FROM follow_ups").fetchall()
    assert [tuple(r) for r in follow] == [("How did the Acme interview go?", "2026-11-05", "open")]
    assert passes(db)[0]["origin"] == "model" and passes(db)[0]["updated"] == 1


async def test_a_pass_never_touches_a_memory_changed_meanwhile(db, clock, owner):
    memory = MemoryService(db, clock)
    old = memory.remember(owner, "fact", "Uses Eclipse for Java.", [], "m1", **OWN)
    memory.edit(owner, old["id"], "Uses IntelliJ for Java.", old["revision"], "e1")
    job = type("J", (), {"ctx": owner, "workspace_id": "workspace-a",
                         "payload": {"study_session_id": "s-1"}})()  # fmt: skip
    counts = consolidation.apply(
        db, clock, job, result([op("Uses VS Code.", "update", old["id"], kind="fact")]),
        origin="model", seen={old["id"]: old["revision"]}, personal=False,
        today=clock.now().date(), messages=[], started_on="2026-10-22",
    )  # fmt: skip
    assert counts["updated"] == 0
    assert [m["text"] for m in live_memories(db)] == ["Uses IntelliJ for Java."]


async def test_personal_sessions_propose_everything(db, clock, owner, me_space):
    session = StudySessions(db, clock).current(owner)
    ContinuityService(db, clock).note_use(owner, me_space)
    talk(db, clock, owner, session, [("user", "Remember that my doctor visit is on Thursday.")],
         workspace=me_space)  # fmt: skip
    await close_and_run(db, clock, owner)
    assert live_memories(db) == []
    proposals = MemoryService(db, clock).proposals(owner)
    assert len(proposals) == 1 and proposals[0]["personal"]


def test_pass_output_checks_targets_and_dates():
    data = result([op("x", "update", "unknown")], follow_ups=[{"text": "y", "due_on": "Thu"}],
                  done=[{"id": "nope", "outcome": ""}])  # fmt: skip
    found = consolidation.problems(data, {"targets": ["known"], "follow_ups": []})
    assert len(found) == 3


# The save policy (R5) and the memory record changes (R3, R4)


def said(db, clock, owner, *lines, thread="t1"):
    """His messages in one thread; returns {"thread_id", "message_id"} of each, in order."""
    session = StudySessions(db, clock).current(owner)
    talk(db, clock, owner, session, [("user", line) for line in lines], thread=thread)
    return [{"thread_id": thread, "message_id": f"{thread}-m{i}"} for i in range(len(lines))]


def test_stated_learning_facts_save_at_once_and_the_rest_is_asked(db, clock, owner):
    memory = MemoryService(db, clock)
    [where] = said(db, clock, owner, "I like diagrams, a thyroid problem slows me down.")
    saved = memory.save_or_propose(owner, "preference", "Likes diagrams.", "s1", stated=True,
                                   **where)  # fmt: skip
    assert saved["state"] == "saved" and saved["memory"]["undo_until"]
    assert saved["memory"]["basis"] == "owner_statement"
    assert saved["memory"]["message_id"] == where["message_id"]
    again = memory.save_or_propose(owner, "preference", "likes diagrams", "s2", stated=True,
                                   **where)  # fmt: skip
    assert again == {"id": saved["id"], "state": "already_memory"}
    # Same words in another scope are a separate memory (companion C1).
    other = memory.save_or_propose(
        owner, "preference", "Likes diagrams.", "s3", stated=True, workspace_id="workspace-a",
        **where,
    )  # fmt: skip
    assert other["state"] == "saved" and other["id"] != saved["id"]
    # "Stated" that his words don't bear out, or with no message at all, is only proposed.
    for request, words, kwargs in [
        ("p0", "Likes Haskell.", {"stated": True, **where}),
        ("p1", "Likes diagrams a lot.", {"stated": False, **where}),
        ("p5", "Likes diagrams.", {"stated": True, "workspace_id": "workspace-a"}),
    ]:
        made = memory.save_or_propose(owner, "note", words, request, **kwargs)
        assert made["state"] == "proposed", request
    proposals = {p["text"]: p for p in memory.proposals(owner)}
    assert proposals["Likes Haskell."]["basis"] == "assistant_hypothesis"
    for request, kwargs in [
        ("p2", {"personal": True}),
        ("p3", {"about_others": True}),
    ]:
        made = memory.save_or_propose(owner, "note", "Likes diagrams.", request, stated=True,
                                      **kwargs)  # fmt: skip
        assert made["state"] == "proposed", request
    health = memory.save_or_propose(owner, "note", "Has a thyroid problem.", "p4",
                                    stated=True, **where)  # fmt: skip
    assert health["state"] == "proposed"
    assert memory.proposals(owner)[-1]["basis"] == "owner_statement"


def test_undo_takes_back_an_automatic_update_and_restores_the_old(db, clock, owner):
    memory = MemoryService(db, clock)
    [where] = said(db, clock, owner, "The interview moved to 5 Nov.")
    old = memory.remember(owner, "fact", "Interview on 3 Nov.", [], "m1", origin="owner",
                          basis="owner_statement")  # fmt: skip
    new = memory.supersede(owner, old["id"], "Interview on 5 Nov.", "u1", origin="auto",
                           **where)  # fmt: skip
    assert [m["text"] for m in live_memories(db)] == ["Interview on 5 Nov."]
    memory.undo(owner, new["id"], "undo-1")
    assert [m["text"] for m in live_memories(db)] == ["Interview on 3 Nov."]
    clock.advance(days=8)
    [later] = said(db, clock, owner, "I use Kotlin now.", thread="t2")
    late = memory.save_or_propose(owner, "fact", "Uses Kotlin.", "s9", stated=True, **later)
    assert late["state"] == "saved"
    clock.advance(days=8)
    with pytest.raises(DomainError):
        memory.undo(owner, late["id"], "undo-2")


def test_a_supersede_the_assistant_makes_needs_his_words(db, clock, owner):
    memory = MemoryService(db, clock)
    old = memory.remember(owner, "fact", "Interview on 3 Nov.", [], "m1", origin="owner",
                          basis="owner_statement")  # fmt: skip
    with pytest.raises(DomainError):
        memory.supersede(owner, old["id"], "Interview on 5 Nov.", "u1", origin="auto")
    with pytest.raises(DomainError):
        memory.supersede(owner, old["id"], "Interview on 5 Nov.", "u2", origin="assistant")
    assert [m["text"] for m in live_memories(db)] == ["Interview on 3 Nov."]


def test_forgetting_scrubs_the_stored_results(db, clock, owner):
    memory = MemoryService(db, clock)
    [where] = said(db, clock, owner, "I work at Acme.")
    saved = memory.save_or_propose(owner, "fact", "Works at Acme.", "s1", stated=True, **where)
    assert saved["state"] == "saved"
    memory.forget(owner, saved["id"], "f1")
    with db.read() as conn:
        stored = [
            r["result_json"] for r in conn.execute("SELECT result_json FROM operation_receipts")
        ]
    assert not any("Acme" in s for s in stored)


def test_sketch_and_recall_respect_scope_and_dates(db, clock, owner):
    memory = MemoryService(db, clock)
    today = clock.now().date()
    memory.remember(owner, "preference", "Likes short answers.", [], "a", **OWN)
    memory.remember(owner, "note", "Doctor visit Thursday.", [], "b", personal=True,
                    **OWN)  # fmt: skip
    memory.remember(owner, "fact", "Exam on Friday.", [], "c", **OWN,
                    valid_until=(today - timedelta(days=1)).isoformat())  # fmt: skip
    with db.write() as conn:
        recall.refresh_sketch(conn, owner, clock, today)
        learning = recall.sketch(conn, owner, "workspace-a", False, today, clock)
        personal = recall.sketch(conn, owner, "workspace-a", True, today, clock)
    assert [m["text"] for m in learning] == ["Likes short answers."]
    assert {m["text"] for m in personal} == {"Likes short answers.", "Doctor visit Thursday."}
    with db.read() as conn:
        found = recall.recall(conn, owner, "workspace-a", False, today,
                              "keep the answers short please", clock=clock,
                              exclude=set())  # fmt: skip
    assert [m["text"] for m in found] == ["Likes short answers."] and found[0]["direct"]


def test_a_used_memory_brought_up_in_a_later_session_counts_as_a_return(db, clock, owner):
    memory = MemoryService(db, clock)
    made = memory.remember(owner, "preference", "Likes Kafka partition diagrams.", [], "a",
                           **OWN, study_session_id="s-1")  # fmt: skip
    shown = [{"id": made["id"], "text": made["text"], "direct": True}]
    later = StudySessions(db, clock).current(owner)
    talk(db, clock, owner, later, [("assistant", "a"), ("assistant", "b")])
    with db.write() as conn:
        used = memory.note_use(conn, owner, "t1-m0", shown,
                               "Here is a Kafka partition diagram for you.", later)  # fmt: skip
        memory.note_use(conn, owner, "t1-m1", shown, "Another Kafka partition diagram.", later)
    assert used == [made["id"]]
    row = next(m for m in live_memories(db) if m["id"] == made["id"])
    assert row["returns"] == 1 and row["uses"] == 2
    assert memory.used_by(owner, "t1-m0")[0]["used"] is True
