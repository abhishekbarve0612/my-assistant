import uuid

import pytest

from assistant.core.contracts import DomainError
from assistant.jobs.service import JobService
from assistant.library.service import LibraryService
from assistant.notebooks.assistance import NotebookAssistance
from assistant.notebooks.service import NotebookService
from test_notebook_documents import document


def test_check_requires_readable_sources_and_clean_queues_once(db, clock, blobs, owner):
    library = LibraryService(db, clock, blobs)
    notes = NotebookService(db, clock, library)
    pid = uuid.uuid4().hex
    draft = notes.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(document=document(), base_draft_revision=0, device_id="test", request_id="ck"),
    )
    saved = notes.commit(
        owner,
        "workspace-a",
        pid,
        dict(checkpoint_id=draft["checkpoint_id"], expected_note_revision=None, request_id="save"),
    )
    service = NotebookAssistance(db, clock, library, JobService(db, clock))
    command = dict(
        action="check",
        note_revision=saved["note_revision"],
        document_hash=saved["document_hash"],
        scope="page",
        selection=None,
        instruction="",
        request_id="assist",
    )
    with pytest.raises(DomainError):
        service.request(owner, pid, command)
    command["action"] = "clean"
    job = service.request(owner, pid, command)
    assert service.request(owner, pid, command).id == job.id
    assert notes.get(owner, pid)["document"] == saved["document"]
    with db.read() as conn:
        assert conn.execute("SELECT count(*) FROM notebook_assistance").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0


def test_acceptance_replay_and_remaining_patch_preserve_history(db, clock, blobs, owner):
    import json

    from test_notebook_documents import P

    library = LibraryService(db, clock, blobs)
    notes = NotebookService(db, clock, library)
    pid = uuid.uuid4().hex
    draft = notes.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(
            document=document("alpha beta"),
            base_draft_revision=0,
            device_id="test",
            request_id="ck",
        ),
    )
    saved = notes.commit(
        owner,
        "workspace-a",
        pid,
        dict(checkpoint_id=draft["checkpoint_id"], expected_note_revision=None, request_id="save"),
    )
    svc = NotebookAssistance(db, clock, library, JobService(db, clock))
    job = svc.request(
        owner,
        pid,
        dict(
            action="clean",
            note_revision=saved["note_revision"],
            document_hash=saved["document_hash"],
            scope="page",
            selection=None,
            instruction="",
            request_id="assist",
        ),
    )
    patches = [
        dict(
            id="one",
            block_id=P,
            start=0,
            end=5,
            quote="alpha",
            replacement="Alpha",
            explanation="Capitalization",
            code_change=False,
        ),
        dict(
            id="two",
            block_id=P,
            start=6,
            end=10,
            quote="beta",
            replacement="Beta",
            explanation="Capitalization",
            code_change=False,
        ),
    ]
    digest = blobs.put(
        json.dumps(dict(summary="Polish", coverage="Page", patches=patches)).encode()
    )
    with db.write() as conn:
        conn.execute(
            "UPDATE notebook_assistance SET result_blob_digest=?,state='ready' WHERE id=?",
            (digest, job.id),
        )
    cmd = dict(
        action="accept",
        patch_ids=["one"],
        expected_result_revision=1,
        base_draft_revision=saved["draft_revision"],
        expected_note_revision=saved["note_revision"],
        document_hash=saved["document_hash"],
        request_id="accept-one",
    )
    first = svc.decide(owner, job.id, cmd)
    assert svc.decide(owner, job.id, cmd) == first
    current = notes.draft(owner, "workspace-a", pid)
    assert current["document_hash"] == first["page"]["document_hash"]
    second = svc.decide(
        owner,
        job.id,
        dict(
            action="accept",
            patch_ids=["two"],
            expected_result_revision=2,
            base_draft_revision=current["draft_revision"],
            expected_note_revision=first["page"]["note_revision"],
            document_hash=current["document_hash"],
            request_id="accept-two",
        ),
    )
    assert "Alpha" in "".join(
        x["text"] for x in second["page"]["document"]["content"]["content"][0]["content"]
    )


def test_assistance_status_does_not_expose_raw_job_result(db, clock, blobs, owner):
    import json

    library = LibraryService(db, clock, blobs)
    notes = NotebookService(db, clock, library)
    pid = uuid.uuid4().hex
    d = notes.checkpoint(
        owner,
        "workspace-a",
        pid,
        dict(document=document(), base_draft_revision=0, device_id="test", request_id="ck"),
    )
    saved = notes.commit(
        owner,
        "workspace-a",
        pid,
        dict(checkpoint_id=d["checkpoint_id"], expected_note_revision=None, request_id="save"),
    )
    svc = NotebookAssistance(db, clock, library, JobService(db, clock))
    job = svc.request(
        owner,
        pid,
        dict(
            action="clean",
            note_revision=saved["note_revision"],
            document_hash=saved["document_hash"],
            scope="page",
            selection=None,
            instruction="",
            request_id="assist",
        ),
    )
    with db.write() as conn:
        conn.execute(
            "UPDATE jobs SET result_json=? WHERE id=?",
            (json.dumps({"private": "source-derived material"}), job.id),
        )
    assert "result" not in svc.get(owner, job.id)["job"]


def test_context_excludes_images_and_bounds_selected_passage():
    from assistant.notebooks.context import writing_context

    doc = document("A concept")
    context = writing_context(doc, {"scope": "page", "action": "clean"})
    assert context["blocks"][0]["text"] == "A concept"
    assert "annotations" not in context
    with pytest.raises(DomainError):
        writing_context(
            doc,
            {
                "scope": "selection",
                "action": "clean",
                "selection": {"block_ids": ["missing"], "start": 0, "end": 2, "quote": "A "},
            },
        )
