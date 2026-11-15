import uuid

import pytest

from assistant.core.contracts import DomainError
from assistant.library.service import LibraryService
from assistant.notebooks.service import NotebookService
from test_notebook_documents import document


def test_checkpoint_commit_replay_and_canonical_history(db, clock, blobs, owner):
    service = NotebookService(db, clock, LibraryService(db, clock, blobs))
    pid = uuid.uuid4().hex
    command = dict(
        document=document(),
        base_draft_revision=0,
        expected_note_revision=None,
        parent_id=None,
        device_id="one",
        request_id="checkpoint",
    )
    draft = service.checkpoint(owner, "workspace-a", pid, command)
    assert service.checkpoint(owner, "workspace-a", pid, command) == draft
    commit = dict(
        checkpoint_id=draft["checkpoint_id"],
        expected_note_revision=None,
        expected_tree_revision=None,
        request_id="commit",
    )
    saved = service.commit(owner, "workspace-a", pid, commit)
    assert saved["page_id"] == pid
    assert saved["document"]["content"]["content"][0]["content"][0]["text"] == "A😀é B"
    assert service.commit(owner, "workspace-a", pid, commit) == saved
    with pytest.raises(DomainError):
        service.checkpoint(owner, "workspace-a", pid, {**command, "request_id": "obsolete"})
    with pytest.raises(DomainError):
        service.library.apply(
            owner,
            "workspace-a",
            {
                "type": "edit_note",
                "note_id": pid,
                "expected_note_revision": saved["note_revision"],
                "html": "bad",
            },
            service.library.tree(owner, "workspace-a")["revision"],
            "raw",
        )


def test_foreign_page_and_changed_request_are_rejected(db, clock, blobs, owner, other_owner):
    service = NotebookService(db, clock, LibraryService(db, clock, blobs))
    pid = uuid.uuid4().hex
    command = dict(
        document=document(),
        base_draft_revision=0,
        expected_note_revision=None,
        parent_id=None,
        device_id="one",
        request_id="checkpoint",
    )
    service.checkpoint(owner, "workspace-a", pid, command)
    with pytest.raises(DomainError):
        service.checkpoint(other_owner, "workspace-a", pid, {**command, "request_id": "other"})
    with pytest.raises(DomainError):
        service.checkpoint(owner, "workspace-a", pid, {**command, "device_id": "two"})


def test_atomic_failure_leaves_no_visible_page(db, clock, blobs, owner, monkeypatch):
    service = NotebookService(db, clock, LibraryService(db, clock, blobs))
    pid = uuid.uuid4().hex
    draft = service.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(
            document=document(),
            base_draft_revision=0,
            expected_note_revision=None,
            parent_id=None,
            device_id="one",
            request_id="ck",
        ),
    )
    original = service.library.apply_in

    def fail(*args, **kwargs):
        result = original(*args, **kwargs)
        if result.id == pid:
            raise RuntimeError("forced crash")
        return result

    monkeypatch.setattr(service.library, "apply_in", fail)
    with pytest.raises(RuntimeError):
        service.commit(
            owner,
            "workspace-a",
            pid,
            dict(
                checkpoint_id=draft["checkpoint_id"], expected_note_revision=None, request_id="save"
            ),
        )
    with db.read() as conn:
        assert conn.execute("SELECT 1 FROM library_nodes WHERE id=?", (pid,)).fetchone() is None
        assert (
            conn.execute("SELECT 1 FROM notebook_documents WHERE note_id=?", (pid,)).fetchone()
            is None
        )


def test_late_checkpoint_commit_preserves_newer_draft(db, clock, blobs, owner):
    service = NotebookService(db, clock, LibraryService(db, clock, blobs))
    pid = uuid.uuid4().hex
    first = service.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(
            document=document("first"),
            base_draft_revision=0,
            expected_note_revision=None,
            parent_id=None,
            device_id="one",
            request_id="one",
        ),
    )
    second = service.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(
            document=document("second"),
            base_draft_revision=1,
            expected_note_revision=None,
            parent_id=None,
            device_id="one",
            request_id="two",
        ),
    )
    service.commit(
        owner,
        "workspace-a",
        pid,
        dict(checkpoint_id=first["checkpoint_id"], expected_note_revision=None, request_id="save"),
    )
    assert service.draft(owner, "workspace-a", pid)["document"] == second["document"]


def test_legacy_assessment_and_raw_rename_cannot_bypass_document(db, clock, blobs, owner):
    from assistant.library.review import ReviewService

    service = NotebookService(db, clock, LibraryService(db, clock, blobs))
    pid = uuid.uuid4().hex
    d = service.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(document=document(), base_draft_revision=0, device_id="one", request_id="ck"),
    )
    service.commit(
        owner,
        "workspace-a",
        pid,
        dict(checkpoint_id=d["checkpoint_id"], expected_note_revision=None, request_id="commit"),
    )
    with pytest.raises(DomainError):
        ReviewService(db, clock, service.library).request(owner, pid, None, "review")
    service.library.apply(
        owner,
        "workspace-a",
        dict(type="rename", node_id=pid, title="New title"),
        service.library.tree(owner, "workspace-a")["revision"],
        "rename",
    )
    assert service.get(owner, pid)["document"]["title"] == "New title"


def test_committed_draft_is_normalized_for_following_save(db, clock, blobs, owner):
    service = NotebookService(db, clock, LibraryService(db, clock, blobs))
    pid = uuid.uuid4().hex
    doc = document()
    doc["title"] = ""
    draft = service.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(document=doc, base_draft_revision=0, device_id="test", request_id="ck"),
    )
    saved = service.commit(
        owner,
        "workspace-a",
        pid,
        dict(checkpoint_id=draft["checkpoint_id"], expected_note_revision=None, request_id="save"),
    )
    recovered = service.draft(owner, "workspace-a", pid)
    assert recovered["document"]["title"] == saved["document"]["title"]
    assert recovered["document_hash"] == saved["document_hash"]
    same = service.commit(
        owner,
        "workspace-a",
        pid,
        dict(
            checkpoint_id=recovered["checkpoint_id"],
            expected_note_revision=saved["note_revision"],
            request_id="again",
        ),
    )
    assert same["note_revision"] == saved["note_revision"]


def test_checkpoint_cannot_convert_legacy_note_in_place(db, clock, blobs, owner):
    library = LibraryService(db, clock, blobs)
    svc = NotebookService(db, clock, library)
    legacy = library.apply(
        owner,
        "workspace-a",
        dict(type="create_note", kind="my_note", title="Legacy", markdown="Original"),
        library.tree(owner, "workspace-a")["revision"],
        "legacy",
    )
    with pytest.raises(DomainError):
        svc.checkpoint(
            owner,
            "workspace-a",
            legacy.id,
            dict(
                document=document(),
                base_draft_revision=0,
                expected_note_revision=legacy.note_revision,
                device_id="test",
                request_id="bad-convert",
            ),
        )


def test_cannot_forge_assistant_origin_in_checkpoint(db, clock, blobs, owner):
    svc = NotebookService(db, clock, LibraryService(db, clock, blobs))
    doc = document()
    doc["origins"] = [
        {
            "kind": "assistant",
            "block_ids": ["00000000000000000000000000000001"],
            "assistance_id": "invented",
            "patch_id": "invented",
        }
    ]
    with pytest.raises(DomainError):
        svc.checkpoint(
            owner,
            "workspace-a",
            uuid.uuid4().hex,
            dict(document=doc, base_draft_revision=0, device_id="test", request_id="forged"),
        )


def test_moving_notebook_root_inside_another_is_rejected(db, clock, blobs, owner):
    lib = LibraryService(db, clock, blobs)
    svc = NotebookService(db, clock, lib)
    a = svc.register(owner, "workspace-a", {"title": "A", "request_id": "a"})
    b = svc.register(owner, "workspace-a", {"title": "B", "request_id": "b"})
    with pytest.raises(DomainError):
        lib.apply(
            owner,
            "workspace-a",
            {"type": "move", "node_id": a["root_id"], "parent_id": b["root_id"]},
            lib.tree(owner, "workspace-a")["revision"],
            "move",
        )
