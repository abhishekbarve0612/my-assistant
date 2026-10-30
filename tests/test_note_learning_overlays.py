import pytest

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.learning.models import AttemptInput
from assistant.sources.models import SourceInput
from v3_support import run_jobs


@pytest.fixture
def note_setup(tmp_path, clock):
    app = create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"], companion_learning_enabled=True),
        clock=clock,
    )
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Queues", "workspace")["id"]
    source = s.sources.ingest(
        ctx,
        workspace,
        SourceInput(
            "markdown",
            "queues.md",
            b"# Queues\n\nA FIFO queue removes items in the order they arrived.\n\n"
            b"## Stacks\n\nA LIFO stack removes the newest item first.\n",
        ),
        "source",
    )
    job = s.notes.make(ctx, workspace, [source.source_id], "notes")
    run_jobs(s)
    saved = s.jobs.get(ctx, job.id).result
    note = s.library.get_note(ctx, saved["note_id"])
    attempt = s.learning.record(
        ctx,
        workspace,
        AttemptInput(None, "How does FIFO work?", "The newest arrival leaves first."),
        "attempt",
    )
    return s, ctx, workspace, source, note, attempt


def overlay(note, attempt, **changes):
    return {
        "note_id": note["id"],
        "revision_id": note["revision"],
        "anchor_key": "whole",
        "kind": "trap",
        "text": "Check arrival order before choosing FIFO or LIFO.",
        "supporting_refs": [{"kind": "attempt", "id": attempt.id}],
        **changes,
    }


def test_overlays_stay_on_their_exact_revision(note_setup):
    s, ctx, workspace, source, note, attempt = note_setup
    original = s.note_overlays.propose(ctx, overlay(note, attempt), "overlay")
    accepted = s.note_overlays.decide(ctx, original["id"], "accept", original["revision"], "accept")
    assert accepted["state"] == "accepted"
    job = s.notes.make(
        ctx,
        workspace,
        [source.source_id],
        "append",
        target_note_id=note["id"],
        input_revision=note["revision"],
    )
    run_jobs(s)
    newer = s.library.get_note(ctx, s.jobs.get(ctx, job.id).result["note_id"])
    assert newer["revision"] != note["revision"]
    assert s.note_overlays.list(ctx, note["id"], newer["revision"])["items"] == []
    assert (
        s.note_overlays.list(ctx, note["id"], note["revision"])["items"][0]["id"] == original["id"]
    )


def test_append_manifests_cover_all_segments_without_duplicate_anchors(note_setup):
    s, ctx, workspace, source, note, _ = note_setup
    for index in range(2):
        job = s.notes.make(
            ctx,
            workspace,
            [source.source_id],
            f"append{index}",
            target_note_id=note["id"],
            input_revision=note["revision"],
        )
        run_jobs(s)
        note = s.library.get_note(ctx, s.jobs.get(ctx, job.id).result["note_id"])
    manifest = s.note_overlays.manifest(ctx, note["id"], note["revision"])
    assert manifest["complete"] and len(manifest["segments"]) == 3
    keys = [a["key"] for segment in manifest["segments"] for a in segment["anchors"]]
    assert len(set(keys)) == len(keys)


def test_skim_is_no_call_and_answer_exposure_is_explicit(note_setup):
    s, ctx, _, _, note, _ = note_setup
    with s.notes.db.read() as conn:
        before = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    skim = s.note_overlays.skim(ctx, note["id"], note["revision"])
    assert skim["question"] and "answer" not in skim["question"]
    revealed = s.note_overlays.reveal_question(ctx, note["id"], note["revision"], "reveal")
    assert revealed["answer"]
    assert s.note_overlays.reveal_question(ctx, note["id"], note["revision"], "reveal") == revealed
    with s.notes.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == before
        assert conn.execute("SELECT COUNT(*) FROM learning_task_exposures").fetchone()[0] == 1


def test_supporting_source_deletion_clears_active_overlay_and_receipt(note_setup):
    s, ctx, _, source, note, attempt = note_setup
    body = overlay(note, attempt, supporting_refs=[{"kind": "source", "id": source.source_id}])
    s.note_overlays.propose(ctx, body, "overlay")
    s.deletions.apply(ctx, "source", source.source_id, "delete-source")
    items = s.note_overlays.list(ctx, note["id"], note["revision"])["items"]
    assert items[0]["state"] == "unavailable" and items[0]["text"] == ""
    replay = s.note_overlays.propose(ctx, body, "overlay")
    assert replay["state"] == "unavailable" and replay["text"] == ""


def test_private_and_cross_workspace_references_are_rejected(note_setup):
    s, ctx, _, _, note, attempt = note_setup
    with pytest.raises(DomainError):
        s.note_overlays.propose(
            ctx,
            overlay(note, attempt, supporting_refs=[{"kind": "reflection", "id": "personal"}]),
            "private",
        )
    other = s.workspaces.create(ctx, "Other", "other")["id"]
    elsewhere = s.learning.record(
        ctx, other, AttemptInput(None, "Question", "Answer"), "other-attempt"
    )
    with pytest.raises(DomainError):
        s.note_overlays.propose(ctx, overlay(note, elsewhere), "cross-scope")


def test_public_overlay_payload_does_not_disclose_unrevealed_answers(note_setup):
    s, ctx, _, _, note, _ = note_setup
    data = s.note_overlays.list(ctx, note["id"], note["revision"])
    questions = [
        segment["question"] for segment in data["manifest"]["segments"] if segment.get("question")
    ]
    assert questions and all("answer" not in question for question in questions)
