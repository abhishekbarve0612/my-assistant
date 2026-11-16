import uuid
import zipfile

from assistant.library.service import LibraryService
from assistant.lifecycle import tables
from assistant.lifecycle.export import build_export
from assistant.notebooks.service import NotebookService
from test_notebook_documents import document


def test_export_includes_canonical_draft_blobs_and_all_tables(db, clock, blobs, owner, tmp_path):
    svc = NotebookService(db, clock, LibraryService(db, clock, blobs))
    pid = uuid.uuid4().hex
    draft = svc.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(document=document(), base_draft_revision=0, device_id="test", request_id="ck"),
    )
    saved = svc.commit(
        owner,
        "workspace-a",
        pid,
        dict(
            checkpoint_id=draft["checkpoint_id"], expected_note_revision=None, request_id="commit"
        ),
    )
    target = tmp_path / "export.zip"
    manifest = build_export(db, owner, target, clock.now().isoformat())
    assert "data/notebook_documents.json" in manifest["files"]
    assert "data/notebook_checkpoints.json" in manifest["files"]
    with db.read() as conn:
        assert not tables.unclassified(
            {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        )
        digest = conn.execute(
            "SELECT blob_digest FROM notebook_documents WHERE note_revision=?",
            (saved["note_revision"],),
        ).fetchone()[0]
    with zipfile.ZipFile(target) as archive:
        assert f"blobs/{digest}" in archive.namelist()
