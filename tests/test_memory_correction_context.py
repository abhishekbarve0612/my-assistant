"""Corrections clear derived prompt text and fence already-running summary writers."""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from assistant.agent.context import ContextPacker
from assistant.app import create_app
from assistant.config import Settings
from assistant.continuity.memory import MemoryService
from assistant.continuity.service import Bookmark, ContinuityService
from assistant.conversations.summaries import SUMMARY_JOB, ThreadSummaries
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS


def setup_chain(db, clock, owner):
    memory = MemoryService(db, clock)
    parent = memory.remember(
        owner, "fact", "OBSOLETE_PARENT", [], "parent", workspace_id="workspace-a"
    )
    child = memory.remember(
        owner,
        "fact",
        "OBSOLETE_CHILD",
        [{"kind": "memory", "id": parent["id"]}],
        "child",
        workspace_id="workspace-a",
        derived_from=[parent["id"]],
    )
    continuity = ContinuityService(db, clock)
    continuity.save(
        owner,
        "workspace-a",
        Bookmark(
            ["OBSOLETE_RESOLVED"],
            "OBSOLETE_DIFFICULTY",
            "OBSOLETE_BOOKMARK",
            [{"kind": "memory", "id": child["id"]}],
            "",
        ),
        None,
        "bookmark",
    )
    now = clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
            " VALUES ('thread', ?, 'workspace-a', 'Memory', 'tutor', ?)",
            (owner.owner_id, now),
        )
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " user_message_id, created_at) VALUES ('turn', ?, 'thread', 'workspace-a', 'turn',"
            " 'tutor', 'completed', 'user', ?)",
            (owner.owner_id, now),
        )
        for i in range(46):
            conn.execute(
                "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                " state, created_at) VALUES (?, ?, 'thread', 'turn', ?, ?, ?, 'complete', ?)",
                (
                    f"message-{i}",
                    owner.owner_id,
                    i,
                    "user" if i % 2 == 0 else "assistant",
                    "OBSOLETE_CHILD" if i == 0 else f"Message {i}",
                    now,
                ),
            )
        conn.execute(
            "INSERT INTO thread_summaries (thread_id, owner_id, upto, text, updated_at)"
            " VALUES ('thread', ?, 10, 'OBSOLETE_SUMMARY', ?)",
            (owner.owner_id, now),
        )
    return memory, continuity, parent, child


def packed(continuity, owner):
    packer = ContextPacker(SimpleNamespace(continuity=continuity))
    pack = packer.pack(owner, "workspace-a", "tutor", "Continue")
    return packer.render_slow(pack) + packer.render_volatile(pack)


def test_edit_invalidates_children_bookmarks_and_summary_before_next_pack(db, clock, owner):
    memory, continuity, parent, child = setup_chain(db, clock, owner)
    assert "OBSOLETE_CHILD" in packed(continuity, owner)
    memory.edit(owner, parent["id"], "Corrected parent", parent["revision"], "edit")
    next_prompt = packed(continuity, owner) + ThreadSummaries(db, clock).block(owner, "thread")
    assert "Corrected parent" in next_prompt
    assert "OBSOLETE" not in next_prompt
    with pytest.raises(DomainError):
        memory.get(owner, child["id"])


def test_forget_scrubs_descendant_text_refs_and_replay_receipts(db, clock, owner):
    memory, continuity, parent, child = setup_chain(db, clock, owner)
    memory.forget(owner, parent["id"], "forget")
    with db.read() as conn:
        rows = conn.execute("SELECT text, refs_json FROM memory_records").fetchall()
        receipts = conn.execute(
            "SELECT result_json FROM operation_receipts WHERE owner_id=?", (owner.owner_id,)
        ).fetchall()
    assert all(row["text"] == "" and json.loads(row["refs_json"]) == [] for row in rows)
    assert "OBSOLETE" not in json.dumps([row[0] for row in receipts])
    assert "OBSOLETE" not in packed(continuity, owner)
    replay = memory.remember(
        owner, "fact", "OBSOLETE_PARENT", [], "parent", workspace_id="workspace-a"
    )
    assert replay.get("state") == "forgotten" and "OBSOLETE" not in json.dumps(replay)
    assert memory.list(owner) == []


def test_running_summary_cannot_publish_after_correction(db, clock, owner):
    memory, _, parent, _ = setup_chain(db, clock, owner)
    job = SimpleNamespace(
        payload={"thread_id": "thread", "upto": 10, "memory_epoch": 0}, owner_id=owner.owner_id
    )
    result = {
        "upto": 10,
        "summary": "OBSOLETE_LATE_SUMMARY",
        "at": clock.now().isoformat(),
        "memory_epoch": 0,
    }
    memory.edit(owner, parent["id"], "Corrected parent", parent["revision"], "edit")
    with db.write() as conn:
        HANDLERS[SUMMARY_JOB].publish(job, result)(conn)
    assert "OBSOLETE" not in ThreadSummaries(db, clock).block(owner, "thread")
    with db.read() as conn:
        saved = conn.execute(
            "SELECT text FROM thread_summaries WHERE thread_id='thread'"
        ).fetchone()
    assert saved is None or "OBSOLETE" not in saved["text"]


def test_api_correction_changes_actual_context_packer(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    services = app.state.services
    owner = services.identity.local_context()
    workspace = services.workspaces.create(owner, "Memory", "w")["id"]
    parent = services.memory.remember(owner, "fact", "Old fact", [], "p", workspace_id=workspace)
    services.memory.remember(
        owner, "fact", "Old inference", [], "c", workspace_id=workspace, derived_from=[parent["id"]]
    )
    with TestClient(app) as client:
        result = client.patch(
            f"/api/v1/memory/{parent['id']}",
            headers={"X-Assistant-Request": "1"},
            json={
                "text": "New fact",
                "expected_revision": parent["revision"],
                "request_id": "edit",
            },
        )
        assert result.status_code == 200
    packer = ContextPacker(services)
    prompt = packer.render_slow(packer.pack(owner, workspace, "tutor", "Continue"))
    assert "New fact" in prompt
    assert "Old fact" not in prompt and "Old inference" not in prompt


def test_forgetting_short_text_does_not_scrub_unrelated_memory_receipts(db, clock, owner):
    memory = MemoryService(db, clock)
    short = memory.remember(owner, "fact", "a", [], "short")
    other = memory.remember(owner, "fact", "An unrelated fact", [], "other")
    memory.forget(owner, short["id"], "forget")
    replay = memory.remember(owner, "fact", "An unrelated fact", [], "other")
    assert replay == other


def test_bookmark_retry_after_forget_returns_scrubbed_bookmark(db, clock, owner):
    memory, continuity, parent, child = setup_chain(db, clock, owner)
    memory.forget(owner, parent["id"], "forget")
    replay = continuity.save(
        owner,
        "workspace-a",
        Bookmark(
            ["OBSOLETE_RESOLVED"],
            "OBSOLETE_DIFFICULTY",
            "OBSOLETE_BOOKMARK",
            [{"kind": "memory", "id": child["id"]}],
            "",
        ),
        None,
        "bookmark",
    )
    assert "OBSOLETE" not in json.dumps(replay.to_json())
    assert "OBSOLETE" not in packed(continuity, owner)


@pytest.mark.parametrize("correction", ["edit", "forget"])
@pytest.mark.parametrize("prior_bookmark", [False, True])
def test_running_bookmark_job_cannot_publish_after_memory_change(
    db, clock, owner, correction, prior_bookmark
):
    from assistant.continuity.service import WRITE_BOOKMARK
    from assistant.jobs.service import JobService

    memory = MemoryService(db, clock)
    parent = memory.remember(
        owner, "fact", "OBSOLETE_PARENT", [], "parent", workspace_id="workspace-a"
    )
    continuity = ContinuityService(db, clock)
    if prior_bookmark:
        continuity.save(
            owner, "workspace-a", Bookmark([], None, "Owner choice", [], ""), None, "owner-bookmark"
        )
    continuity.note_use(owner, "workspace-a")
    job_ids = continuity.close_session(owner)
    jobs = JobService(db, clock)
    job = jobs.claim("memory-test-worker")
    assert job.id in job_ids and job.kind == WRITE_BOOKMARK
    result = {
        "bookmark": {
            "resolved": [],
            "difficulty": None,
            "next_step": "OBSOLETE_LATE_BOOKMARK",
            "refs": [],
        },
        "revision": "stale-result",
        "created_at": clock.now().isoformat(),
        "origin": "model",
    }
    if correction == "forget":
        memory.forget(owner, parent["id"], "correct")
    else:
        memory.edit(owner, parent["id"], "Corrected parent", parent["revision"], "correct")
    handler = HANDLERS[WRITE_BOOKMARK]
    finished = jobs.finish(
        job,
        "memory-test-worker",
        result,
        publish=handler.publish(job, result),
        revision_of=handler.revision_of(job),
    )
    assert finished.state != "succeeded"
    assert "OBSOLETE" not in str(continuity.resume(owner, "workspace-a"))
    assert "OBSOLETE" not in packed(continuity, owner)
    if prior_bookmark:
        assert continuity.resume(owner, "workspace-a").next_step == "Owner choice"


def test_queued_bookmark_job_is_fenced_before_it_can_claim_old_inputs(db, clock, owner):
    from assistant.jobs.service import JobService

    memory = MemoryService(db, clock)
    parent = memory.remember(
        owner, "fact", "OBSOLETE_PARENT", [], "parent", workspace_id="workspace-a"
    )
    continuity = ContinuityService(db, clock)
    continuity.note_use(owner, "workspace-a")
    job_ids = continuity.close_session(owner)
    memory.forget(owner, parent["id"], "forget")
    jobs = JobService(db, clock)
    assert jobs.get(owner, job_ids[0]).state == "cancelled"
    # The session memory pass reads memory when it runs, so it stays queued; nothing that
    # would publish the old inputs may be claimed.
    claimed = []
    while (job := jobs.claim("memory-test-worker")) is not None:
        claimed.append(job.kind)
    assert "write_bookmark" not in claimed


def test_obsolete_update_proposal_is_absent_from_full_next_turn_context(tmp_path, clock):
    from assistant.agent.everyday import today_snapshot

    app = create_app(Settings(data_dir=tmp_path), clock=clock)
    services = app.state.services
    owner = services.identity.local_context()
    workspace = services.workspaces.create(owner, "Memory", "w")["id"]
    thread = services.workspaces.create_thread(owner, workspace, "Memory", "tutor", "thread")["id"]
    parent = services.memory.remember(
        owner, "fact", "OBSOLETE_PENDING_CLAIM", [], "parent", workspace_id=workspace
    )
    update = services.memory.propose(
        owner, "fact", "OBSOLETE_PENDING_CLAIM", "update", workspace_id=workspace
    )
    assert any(
        item["title"] == "OBSOLETE_PENDING_CLAIM"
        for item in today_snapshot(services, owner, workspace, False)["waiting_for_ok"]
    )
    services.memory.edit(owner, parent["id"], "Corrected parent", parent["revision"], "correct")
    slow, volatile = ContextPacker(services)(owner, workspace, thread, "tutor", "Continue")
    assert "OBSOLETE_PENDING_CLAIM" not in slow + volatile
    assert services.memory.proposals(owner) == []
    with pytest.raises(DomainError) as error:
        services.memory.accept_proposal(owner, update["id"], "accept")
    assert error.value.code == "stale_revision"
    assert (
        services.memory.propose(
            owner, "fact", "OBSOLETE_PENDING_CLAIM", "update", workspace_id=workspace
        ).get("state")
        != "proposed"
    )
