"""Memory identity, evidence and confirmation must survive the service/API boundary."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.continuity.memory import MemoryService
from assistant.continuity.service import ContinuityService
from assistant.core.contracts import DomainError
from assistant.learning.models import AttemptInput
from assistant.learning.service import LearningService


@pytest.fixture
def memory(db, clock):
    return MemoryService(db, clock)


def attempt(db, clock, owner, workspace="workspace-a", request="attempt"):
    made = LearningService(db, clock).record(
        owner,
        workspace,
        AttemptInput(None, "Explain a lock", "It guards shared state", 0, []),
        request,
    )
    return {"kind": "attempt", "id": made.id}


@pytest.mark.parametrize("difference", ["personal", "workspace", "global", "kind"])
def test_same_words_in_distinct_scopes_are_distinct_proposals(db, clock, owner, memory, difference):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at)"
            " VALUES ('second', ?, 'Second', ?)",
            (owner.owner_id, clock.now().isoformat()),
        )
    first = memory.propose(owner, "fact", "Likes diagrams", "first", workspace_id="workspace-a")
    scope = {"workspace_id": "workspace-a"}
    kind = "fact"
    if difference == "personal":
        scope["personal"] = True
    elif difference == "workspace":
        scope["workspace_id"] = "second"
    elif difference == "global":
        scope["workspace_id"] = None
    else:
        kind = "preference"
    second = memory.propose(owner, kind, "Likes diagrams", "second", **scope)
    assert second["state"] == "proposed"
    assert second["id"] != first["id"]


def test_acceptance_preserves_checked_attempt_and_message_provenance(db, clock, owner, memory):
    ref = attempt(db, clock, owner)
    now = clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
            " VALUES ('thread', ?, 'workspace-a', 'Locks', 'tutor', ?)",
            (owner.owner_id, now),
        )
    proposal = memory.propose(
        owner,
        "difficulty",
        "Needs practice with locks",
        "p",
        workspace_id="workspace-a",
        supporting_refs=[ref],
        basis="observed_attempts",
        thread_id="thread",
    )
    result = memory.accept_proposal(owner, proposal["id"], "accept")
    assert result["refs"] == [ref]
    assert result["basis"] == "observed_attempts"
    assert result["thread_id"] == "thread"
    assert datetime.fromisoformat(result["last_confirmed_at"]) == clock.now()
    assert memory.accept_proposal(owner, proposal["id"], "accept") == result
    with db.read() as conn:
        links = conn.execute(
            "SELECT to_kind, to_id FROM provenance_links WHERE from_kind='memory' AND from_id=?",
            (result["id"],),
        ).fetchall()
    assert ("attempt", ref["id"]) in [tuple(row) for row in links]


def test_owner_rewording_drops_observed_claim_and_refs(db, clock, owner, memory):
    ref = attempt(db, clock, owner)
    p = memory.propose(
        owner,
        "difficulty",
        "Needs practice with locks",
        "p",
        workspace_id="workspace-a",
        supporting_refs=[ref],
        basis="observed_attempts",
    )
    record = memory.accept_proposal(owner, p["id"], "accept", "Prefers quiet study")
    assert record["basis"] == "owner_statement"
    assert record["refs"] == []


def test_richer_evidence_is_a_reviewable_update_to_same_record(db, clock, owner, memory):
    original = memory.remember(
        owner, "difficulty", "Needs practice with locks", [], "m", workspace_id="workspace-a"
    )
    ref = attempt(db, clock, owner)
    proposal = memory.propose(
        owner,
        "difficulty",
        original["text"],
        "p",
        workspace_id="workspace-a",
        supporting_refs=[ref],
        basis="observed_attempts",
    )
    assert proposal["state"] == "proposed"
    assert memory.get(owner, original["id"])["basis"] == "legacy_unknown"
    pending = memory.proposals(owner)[0]
    assert pending["update_record_id"] == original["id"]
    assert pending["expected_revision"] == original["revision"]
    accepted = memory.accept_proposal(owner, proposal["id"], "accept")
    assert accepted["id"] == original["id"]
    assert accepted["basis"] == "observed_attempts"
    assert accepted["revision"] != original["revision"]
    assert len(memory.list(owner)) == 1
    assert memory.propose(
        owner,
        "difficulty",
        original["text"],
        "repeat",
        workspace_id="workspace-a",
        supporting_refs=[ref],
        basis="observed_attempts",
    ) == {"id": original["id"], "state": "already_memory"}


def test_stale_update_cannot_overwrite_owner_correction(db, clock, owner, memory):
    original = memory.remember(owner, "fact", "Likes locks", [], "m", workspace_id="workspace-a")
    p = memory.propose(
        owner, "fact", "Likes locks", "p", workspace_id="workspace-a", basis="assistant_hypothesis"
    )
    memory.edit(owner, original["id"], "Prefers semaphores", original["revision"], "edit")
    with pytest.raises(DomainError) as error:
        memory.accept_proposal(owner, p["id"], "accept")
    assert error.value.code == "stale_revision"
    assert memory.get(owner, original["id"])["text"] == "Prefers semaphores"


@pytest.mark.parametrize("basis", ["owner_statement", "observed_attempts"])
def test_assistant_cannot_self_certify_basis(owner, memory, basis):
    with pytest.raises(DomainError):
        memory.remember(owner, "fact", "An unsupported claim", [], "m", basis=basis)
    with pytest.raises(DomainError):
        memory.propose(owner, "fact", "An unsupported claim", "p", basis=basis)


def test_observation_requires_available_same_scope_attempts(db, clock, owner, other_owner, memory):
    ref = attempt(db, clock, other_owner, "workspace-b")
    with pytest.raises(DomainError):
        memory.propose(
            owner,
            "fact",
            "Practises locks",
            "p",
            workspace_id="workspace-a",
            supporting_refs=[ref],
            basis="observed_attempts",
        )


def test_acceptance_rechecks_deleted_support(db, clock, owner, memory):
    ref = attempt(db, clock, owner)
    p = memory.propose(
        owner,
        "fact",
        "Practises locks",
        "p",
        workspace_id="workspace-a",
        supporting_refs=[ref],
        basis="observed_attempts",
    )
    with db.write() as conn:
        conn.execute("DELETE FROM attempts WHERE id=?", (ref["id"],))
    with pytest.raises(DomainError):
        memory.accept_proposal(owner, p["id"], "accept")
    assert memory.list(owner) == []
    assert memory.proposals(owner)[0]["state"] == "proposed"


def test_disabled_memory_refuses_pending_acceptance(owner, memory):
    p = memory.propose(owner, "fact", "Likes diagrams", "p")
    memory.update_settings(owner, {"memory_enabled": False}, "off")
    with pytest.raises(DomainError):
        memory.accept_proposal(owner, p["id"], "accept")
    assert memory.list(owner) == []


def test_expired_hypothesis_is_excluded_but_owner_fact_is_flagged(db, clock, owner, memory):
    review = (clock.now() + timedelta(days=1)).isoformat()
    p = memory.propose(owner, "fact", "Maybe prefers mornings", "p", review_after=review)
    hypothesis = memory.accept_proposal(owner, p["id"], "accept")
    fact = memory.remember(
        owner,
        "fact",
        "Works in mornings",
        [],
        "fact",
        origin="owner",
        basis="owner_statement",
        review_after=review,
    )
    clock.advance(days=2)
    inputs = ContinuityService(db, clock).context_inputs(owner, "workspace-a", "tutor")
    assert [row["text"] for row in inputs["memory"]] == ["Works in mornings"]
    assert memory.explain(owner, hypothesis["id"])["freshness"] == "expired"
    assert memory.explain(owner, fact["id"])["freshness"] == "review_due"


def test_explanation_route_is_owned_and_read_only(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    memory = app.state.services.memory
    owner = app.state.services.identity.local_context()
    record = memory.remember(owner, "fact", "Likes diagrams", [], "m")
    with TestClient(app) as client:
        result = client.get(f"/api/v1/memory/{record['id']}/explanation")
        assert result.status_code == 200
        assert result.json()["basis"] == "legacy_unknown"
        assert result.json()["can_edit"] and result.json()["can_forget"]
        assert client.get("/api/v1/memory/missing/explanation").status_code == 404


def test_receipt_identity_includes_evidence_metadata(db, clock, owner, memory):
    memory.propose(owner, "fact", "Likes diagrams", "same")
    with pytest.raises(DomainError) as error:
        memory.propose(owner, "fact", "Likes diagrams", "same", review_after="2027-01-01T00:00:00Z")
    assert error.value.code == "request_id_conflict"


def test_acceptance_conflicts_if_scoped_record_appeared_after_proposal(owner, memory):
    p = memory.propose(owner, "fact", "Likes diagrams", "p")
    memory.remember(owner, "fact", "Likes diagrams", [], "m")
    with pytest.raises(DomainError) as error:
        memory.accept_proposal(owner, p["id"], "accept")
    assert error.value.code == "stale_revision"
    assert len(memory.list(owner)) == 1


def test_direct_remember_changed_metadata_requires_review(owner, memory):
    record = memory.remember(owner, "fact", "Likes diagrams", [], "m")
    same = memory.remember(owner, "fact", "likes diagrams!", [], "same")
    assert same["id"] == record["id"]
    changed = memory.remember(
        owner, "fact", "Likes diagrams", [], "changed", origin="owner", basis="owner_statement"
    )
    assert changed["state"] == "proposed"
    assert memory.get(owner, record["id"])["basis"] == "legacy_unknown"
    confirmed = memory.accept_proposal(owner, changed["id"], "confirm")
    assert confirmed["id"] == record["id"] and confirmed["basis"] == "owner_statement"


def test_deleted_support_is_never_exposed_as_available(db, clock, owner, memory):
    ref = attempt(db, clock, owner)
    p = memory.propose(
        owner,
        "fact",
        "Practises locks",
        "p",
        workspace_id="workspace-a",
        supporting_refs=[ref],
        basis="observed_attempts",
    )
    record = memory.accept_proposal(owner, p["id"], "accept")
    with db.write() as conn:
        conn.execute("DELETE FROM attempts WHERE id=?", (ref["id"],))
    explanation = memory.explain(owner, record["id"])
    assert explanation["supporting_refs"] == []
    assert ref["id"] not in str(explanation)


@pytest.mark.fresh_database
def test_legacy_migration_labels_without_guessing_owner_origin(tmp_path, clock, monkeypatch):
    from assistant.core import migrations
    from assistant.core.db import Database

    database = Database(tmp_path / "legacy.sqlite3")
    all_migrations = migrations.MIGRATIONS
    with monkeypatch.context() as patch:
        patch.setattr(
            migrations, "MIGRATIONS", [step for step in all_migrations if step[0] != 1270]
        )
        migrations.migrate(database)
    now = clock.now().isoformat()
    with database.write() as conn:
        conn.execute("INSERT INTO owners VALUES ('legacy', 'Legacy', 'UTC', ?)", (now,))
        conn.execute(
            "INSERT INTO memory_records (id, owner_id, kind, text, refs_json, origin, state,"
            " revision, created_at, updated_at)"
            " VALUES ('record', 'legacy', 'fact', 'A fact', '[]', 'owner', 'active', 'r', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO memory_proposals (id, owner_id, kind, text, origin, state, created_at)"
            " VALUES ('proposal', 'legacy', 'fact', 'A claim', 'conversation', 'proposed', ?)",
            (now,),
        )
    migrations.migrate(database)
    with database.read() as conn:
        record = conn.execute(
            "SELECT basis, last_confirmed_at, revision FROM memory_records"
        ).fetchone()
        proposal = conn.execute("SELECT basis, refs_json FROM memory_proposals").fetchone()
    assert tuple(record) == ("legacy_unknown", None, "r")
    assert tuple(proposal) == ("legacy_unknown", "[]")


def source_thread(db, clock, owner, *, personal=True):
    from assistant.workspaces.service import WorkspaceService

    service = WorkspaceService(db, clock)
    if personal:
        space = service.personal_space(owner, "private-space")
        workspace, thread = space["workspace_id"], space["thread"]["id"]
    else:
        workspace = "workspace-a"
        thread = service.create_thread(owner, workspace, "Source", "tutor", "source-thread")["id"]
    now = clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " user_message_id, created_at) VALUES ('source-turn', ?, ?, ?, 'source-turn',"
            " 'mentor', 'completed', 'source-message', ?)",
            (owner.owner_id, thread, workspace, now),
        )
        conn.execute(
            "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
            " state, created_at) VALUES ('source-message', ?, ?, 'source-turn', 0, 'user',"
            " 'PRIVATE SOURCE CLAIM', 'complete', ?)",
            (owner.owner_id, thread, now),
        )
    return workspace, thread, "source-message"


@pytest.mark.parametrize("path", ["remember", "propose"])
def test_personal_thread_and_message_cannot_supply_global_learning_memory(
    db, clock, owner, memory, path
):
    _, thread, message = source_thread(db, clock, owner)
    with pytest.raises(DomainError):
        if path == "remember":
            memory.remember(
                owner,
                "fact",
                "PRIVATE SOURCE CLAIM",
                [],
                "leak",
                thread_id=thread,
                message_id=message,
            )
        else:
            memory.propose(
                owner, "fact", "PRIVATE SOURCE CLAIM", "leak", thread_id=thread, message_id=message
            )
    assert memory.list(owner) == []
    for role in ("tutor", "coach"):
        assert "PRIVATE SOURCE CLAIM" not in str(
            ContinuityService(db, clock).context_inputs(owner, "workspace-a", role)
        )


def test_personal_source_can_supply_explicit_personal_memory(db, clock, owner, memory):
    _, thread, message = source_thread(db, clock, owner)
    p = memory.propose(
        owner,
        "fact",
        "PRIVATE SOURCE CLAIM",
        "p",
        personal=True,
        thread_id=thread,
        message_id=message,
    )
    record = memory.accept_proposal(owner, p["id"], "accept")
    assert record["personal"] and record["message_id"] == message
    assert "PRIVATE SOURCE CLAIM" not in str(
        ContinuityService(db, clock).context_inputs(owner, "workspace-a", "tutor")
    )


def test_acceptance_rechecks_source_workspace_privacy(db, clock, owner, memory):
    workspace, thread, message = source_thread(db, clock, owner, personal=False)
    p = memory.propose(
        owner, "fact", "PRIVATE SOURCE CLAIM", "p", thread_id=thread, message_id=message
    )
    with db.write() as conn:
        conn.execute("UPDATE workspaces SET personal=1 WHERE id=?", (workspace,))
    with pytest.raises(DomainError):
        memory.accept_proposal(owner, p["id"], "accept")
    assert memory.list(owner) == []


def test_personal_generic_action_reference_cannot_supply_learning_memory(db, clock, owner, memory):
    from assistant.coaching.models import ActionDraft
    from assistant.coaching.service import CoachingService

    workspace, _, _ = source_thread(db, clock, owner)
    action = CoachingService(db, clock).create_on_request(
        owner,
        workspace,
        ActionDraft("todo", None, "Private action", "Requested private action", 0, "", None, None),
        "private-action",
    )
    with pytest.raises(DomainError):
        memory.propose(
            owner,
            "fact",
            "PRIVATE ACTION CLAIM",
            "p",
            supporting_refs=[{"kind": "action", "id": action["id"]}],
        )
    assert memory.list(owner) == []


@pytest.mark.parametrize("changed_basis", [False, True])
@pytest.mark.parametrize("correction", ["edit", "forget"])
def test_new_derived_parent_is_reviewable_and_acceptance_preserves_cascade(
    db, clock, owner, memory, changed_basis, correction
):
    parent = memory.remember(owner, "fact", "Source", [], "parent")
    child = memory.remember(owner, "fact", "DERIVED CONTENT", [], "child")
    metadata = {"origin": "owner", "basis": "owner_statement"} if changed_basis else {}
    update = memory.remember(
        owner, "fact", "DERIVED CONTENT", [], "update", derived_from=[parent["id"]], **metadata
    )
    assert update["state"] == "proposed"
    proposal = memory.proposals(owner)[0]
    assert {"kind": "memory", "id": parent["id"]} in proposal["refs"]
    accepted = memory.accept_proposal(owner, update["id"], "accept")
    assert accepted["id"] == child["id"]
    assert {"kind": "memory", "id": parent["id"]} in accepted["refs"]
    if correction == "forget":
        memory.forget(owner, parent["id"], "correct")
    else:
        memory.edit(owner, parent["id"], "Corrected source", parent["revision"], "correct")
    with pytest.raises(DomainError):
        memory.get(owner, child["id"])
    replay = memory.remember(
        owner, "fact", "DERIVED CONTENT", [], "update", derived_from=[parent["id"]], **metadata
    )
    assert "DERIVED CONTENT" not in str(replay)
    assert "DERIVED CONTENT" not in str(memory.list(owner))
