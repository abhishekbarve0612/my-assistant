import pytest

from assistant.library.models import parse_operation
from assistant.library.service import LibraryService, _Change


def create(service, owner, revision, request_id="create-1"):
    return service.apply(
        owner,
        "workspace-a",
        parse_operation(
            {
                "type": "create_note",
                "kind": "my_note",
                "title": "Mine",
                "markdown": "what I understood",
            }
        ),
        revision,
        request_id,
    )


def test_crash_between_blob_write_and_metadata_commit(db, clock, blobs, owner, monkeypatch):
    service = LibraryService(db, clock, blobs)
    revision = service.tree(owner, "workspace-a")["revision"]

    def crash(*_args, **_kwargs):
        raise RuntimeError("power cut")

    monkeypatch.setattr(_Change, "add_revision", crash)
    with pytest.raises(RuntimeError):
        create(service, owner, revision)
    # The blob may exist, but nothing visible refers to it and no receipt was stored.
    tree = service.tree(owner, "workspace-a")
    assert tree["nodes"] == [] and tree["revision"] == revision
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM library_nodes").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM note_revisions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM operation_receipts").fetchone()[0] == 0

    monkeypatch.undo()
    result = create(service, owner, revision)  # the same request now succeeds once
    assert service.get_note(owner, result.id)["content"] == "what I understood"
    assert create(service, owner, revision) == result


def test_every_visible_revision_has_its_blob(db, clock, blobs, owner):
    service = LibraryService(db, clock, blobs)
    revision = service.tree(owner, "workspace-a")["revision"]
    result = create(service, owner, revision)
    with db.read() as conn:
        digests = [r[0] for r in conn.execute("SELECT blob_digest FROM note_revisions")]
    assert digests and all(blobs.exists(d) for d in digests)
    assert service.get_note(owner, result.id)["revision"] == result.note_revision
