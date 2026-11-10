import json
import uuid

import pytest

from assistant.audit.service import AuditService
from assistant.core.contracts import DomainError


def exchange(
    db,
    clock,
    owner,
    text="Please always give hints first.",
    answer="Here is the solution.",
    *,
    thread="audit-thread",
    state="completed",
):
    now = clock.now().isoformat()
    turn, user, assistant = (uuid.uuid4().hex for _ in range(3))
    with db.write() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO threads(id,owner_id,workspace_id,title,created_at) "
            "VALUES(?,?,?,'Audit test',?)",
            (thread, owner.owner_id, "workspace-a", now),
        )
        ordinal = conn.execute(
            "SELECT COALESCE(MAX(ordinal),0) FROM messages WHERE thread_id=?", (thread,)
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO "
            "turns(id,owner_id,thread_id,workspace_id,request_id,role,state,us"
            "er_message_id,assistant_message_id,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                turn,
                owner.owner_id,
                thread,
                "workspace-a",
                turn,
                "tutor",
                state,
                user,
                assistant,
                now,
            ),
        )
        for index, (mid, role, body) in enumerate(
            ((user, "user", text), (assistant, "assistant", answer)), 1
        ):
            conn.execute(
                "INSERT INTO "
                "messages(id,owner_id,thread_id,turn_id,ordinal,role,text,state,created_at) "
                "VALUES(?,?,?,?,?,?,?,'complete',?)",
                (mid, owner.owner_id, thread, turn, ordinal + index, role, body, now),
            )
    return turn, user, assistant


def item(user, *, bucket="personal", related_id=None):
    return {
        "bucket": bucket,
        "kind": "preference" if bucket == "personal" else "behavior_failure",
        "origin": "user_statement",
        "anchor_id": user,
        "evidence": [{"message_id": user, "quote": "always give hints first"}],
        "title": "Hints before solutions",
        "requested": "Hints first",
        "observed": "Solution offered",
        "instruction": "Give hints first; show a full solution when I explicitly ask."
        if bucket == "personal"
        else "",
        "scope": "workspace",
        "recovery": "unresolved",
        "related_id": related_id,
        "diagnosis": "The historical model input is unavailable.",
        "certainty": "unknown",
    }


def complete(service, db, run, findings=None):
    with db.write() as conn:
        unit = conn.execute(
            "SELECT id FROM audit_units WHERE run_id=? AND state='pending' ORDER BY "
            "position LIMIT 1",
            (run["id"],),
        ).fetchone()
        service.publish(conn, unit["id"], findings or [])
        conn.execute(
            "UPDATE jobs SET state='succeeded' WHERE id IN "
            "(SELECT job_id FROM audit_units WHERE run_id=? AND state='done')",
            (run["id"],),
        )


def test_empty_run_has_no_model_job(db, clock, owner):
    service = AuditService(db, clock)
    run = service.start(owner, "empty")
    assert run["state"] == "completed"
    assert run["total_units"] == 0
    assert service.list_runs(owner)[0]["summary"] == "Nothing new to review."
    with db.read() as conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM jobs WHERE kind='feedback_audit_unit'").fetchone()[0]
            == 0
        )


def test_snapshot_incremental_old_thread_and_version_upgrade(db, clock, owner):
    first = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "first")
    second = exchange(db, clock, owner)
    complete(service, db, run, [item(first[1])])
    assert service.get(owner, run["id"])["state"] == "completed"
    again = service.start(owner, "second")
    assert again["total_turns"] == 1
    complete(service, db, again)
    import assistant.audit.service as module

    original = module.AUDIT_VERSION
    module.AUDIT_VERSION = "future-version"
    try:
        assert service.start(owner, "new-version")["total_turns"] == 0
    finally:
        module.AUDIT_VERSION = original
    assert service.start(owner, "explicit-rescan", rescan=True)["total_turns"] == 2
    assert second[0] != first[0]


def test_active_turn_waits_for_later_run(db, clock, owner):
    turn, _, _ = exchange(db, clock, owner, state="running")
    service = AuditService(db, clock)
    assert service.start(owner, "running")["total_turns"] == 0
    with db.write() as conn:
        conn.execute("UPDATE turns SET state='completed' WHERE id=?", (turn,))
    assert service.start(owner, "finished")["total_turns"] == 1


def test_one_active_run_and_request_conflict(db, clock, owner, other_owner):
    exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "one")
    assert service.start(owner, "two")["id"] == run["id"]
    with pytest.raises(DomainError):
        service.start(owner, "one", rescan=True)
    with pytest.raises(DomainError):
        service.get(other_owner, run["id"])
    with pytest.raises(DomainError):
        service.start(other_owner, "bad-scope", workspace_ids=["workspace-a"])


def test_source_edit_invalidates_results_and_coverage(db, clock, owner):
    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "source")
    complete(service, db, run, [item(user)])
    assert len(service.findings(owner, run["id"], "workspace-a")) == 1
    with db.write() as conn:
        conn.execute("UPDATE messages SET text='A different request' WHERE id=?", (user,))
    assert service.findings(owner, run["id"], "workspace-a") == []
    assert service.start(owner, "edited")["total_turns"] == 1


def test_stale_snapshot_cannot_publish(db, clock, owner):
    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "stale")
    with db.write() as conn:
        conn.execute("UPDATE messages SET text='Changed' WHERE id=?", (user,))
    with pytest.raises(DomainError, match="changed"):
        complete(service, db, run, [item(user)])
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_coverage").fetchone()[0] == 0


def test_same_occurrence_is_not_counted_twice_and_review_persists(db, clock, owner):
    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "a")
    complete(service, db, run, [item(user), item(user, bucket="app")])
    found = service.findings(owner, run["id"], "workspace-a")
    assert len(found) == 2
    personal = next(x for x in found if x["bucket"] == "personal")
    service.review(owner, personal["id"], "dismissed", "dismiss")
    run2 = service.start(owner, "b", rescan=True)
    complete(service, db, run2, [item(user)])
    found2 = service.findings(owner, run2["id"], "workspace-a")
    assert len(found2) == 1 and found2[0]["occurrences"] == 1
    assert found2[0]["review_state"] == "dismissed"
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM explanation_preferences").fetchone()[0] == 0


def test_thread_deletion_scrubs_findings_without_transcripts_in_jobs(db, clock, owner):
    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "delete")
    complete(service, db, run, [item(user)])
    with db.write() as conn:
        conn.execute("DELETE FROM threads WHERE id='audit-thread'")
    assert service.findings(owner, run["id"], "workspace-a") == []
    with db.read() as conn:
        for row in conn.execute("SELECT payload_json,result_json FROM jobs"):
            assert "hints" not in json.dumps(dict(row))


def test_extraction_version_survives_auditor_upgrade(db, clock, owner, monkeypatch):
    import assistant.audit.service as module

    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "version")
    complete(service, db, run, [item(user)])
    monkeypatch.setattr(module, "AUDIT_VERSION", "future")
    assert service.findings(owner, run["id"], "workspace-a")[0]["version"] == run["version"]


def test_dismissal_only_resurfaces_when_distinct_new_evidence_arrives(db, clock, owner):
    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "dismiss-base")
    complete(service, db, run, [item(user)])
    finding = service.findings(owner, run["id"], "workspace-a")[0]
    service.review(owner, finding["id"], "dismissed", "dismiss-it")
    assert not service.findings(owner, run["id"], "workspace-a")[0]["new_evidence"]
    _, new_user, _ = exchange(db, clock, owner, thread="another-thread")
    later = service.start(owner, "later-evidence")
    complete(service, db, later, [item(new_user, related_id=finding["id"])])
    assert service.findings(owner, later["id"], "workspace-a")[0]["new_evidence"]
