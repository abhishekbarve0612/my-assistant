import threading
import uuid

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.jobs.service import JobService
from assistant.library.models import parse_operation
from assistant.library.service import LibraryService

HEADERS = {"X-Assistant-Request": "1"}


def page(title: str, body: str = "Body") -> str:
    return f"<!doctype html><html><head><title>{title}</title></head><body>{body}</body></html>"


class Library:
    """Drives the service like one browser tab: it remembers the last library revision."""

    def __init__(self, service: LibraryService, ctx, workspace_id: str = "workspace-a") -> None:
        self.service = service
        self.ctx = ctx
        self.workspace_id = workspace_id
        self.revision = service.tree(ctx, workspace_id)["revision"]

    def act(self, actor: str = "owner", request_id: str | None = None, **op):
        result = self.service.apply(
            self.ctx,
            self.workspace_id,
            parse_operation(op),
            self.revision,
            request_id or uuid.uuid4().hex,
            actor=actor,
        )
        self.revision = result.library_revision
        return result

    def names(self, parent_id: str | None = None) -> list[str]:
        tree = self.service.tree(self.ctx, self.workspace_id)
        nodes = tree["nodes"]
        if parent_id is not None:
            nodes = _find(nodes, parent_id)["children"]
        return [n["title"] for n in nodes]


def _find(nodes: list[dict], node_id: str) -> dict:
    for node in nodes:
        if node["id"] == node_id:
            return node
        if node.get("children"):
            found = _find(node["children"], node_id)
            if found:
                return found
    return None


@pytest.fixture
def service(db, clock, blobs) -> LibraryService:
    return LibraryService(db, clock, blobs)


@pytest.fixture
def lib(service, owner) -> Library:
    return Library(service, owner)


def test_nested_folders_and_both_note_kinds(lib, service, owner):
    dsa = lib.act(type="create_folder", title="DSA").id
    binary = lib.act(type="create_folder", parent_id=dsa, title="Binary Search").id
    guide = lib.act(
        type="create_note", parent_id=binary, kind="study_guide", title="Guide", html=page("G")
    )
    mine = lib.act(
        type="create_note", parent_id=binary, kind="my_note", title="Mine", markdown="# Mine\nx"
    )
    assert guide.href == f"/library/notes/{guide.id}"
    assert lib.names(binary) == ["Guide", "Mine"]
    note = service.get_note(owner, mine.id)
    assert note["kind"] == "my_note"
    assert note["format"] == "markdown"
    assert note["content"] == "# Mine\nx"
    assert note["revision"] == mine.note_revision


def test_move_rename_and_reorder_keep_stable_links(lib, service, owner):
    a = lib.act(type="create_folder", title="A").id
    b = lib.act(type="create_folder", title="B").id
    created = lib.act(
        type="create_note", parent_id=a, kind="study_guide", title="N", html=page("N")
    )
    moved = lib.act(type="move", node_id=created.id, parent_id=b)
    renamed = lib.act(type="rename", node_id=created.id, title="Renamed")
    assert moved.href == created.href == renamed.href
    assert service.get_note(owner, created.id)["parent_id"] == b
    lib.act(type="create_note", parent_id=b, kind="study_guide", title="Second", html=page("2"))
    lib.act(type="reorder", node_id=created.id, position=1)
    assert lib.names(b) == ["Second", "Renamed"]
    with pytest.raises(DomainError) as err:
        lib.act(type="reorder", node_id=created.id, position=2)
    assert err.value.code == "invalid"


def test_cycles_and_sibling_collisions_are_rejected(lib):
    a = lib.act(type="create_folder", title="Alpha").id
    b = lib.act(type="create_folder", parent_id=a, title="Beta").id
    with pytest.raises(DomainError) as err:
        lib.act(type="move", node_id=a, parent_id=b)
    assert err.value.code == "invalid"
    with pytest.raises(DomainError):
        lib.act(type="move", node_id=a, parent_id=a)
    with pytest.raises(DomainError) as err:
        lib.act(type="create_folder", title="ALPHA")
    assert err.value.code == "conflict"
    note = lib.act(type="create_note", parent_id=b, kind="my_note", title="x", markdown="x").id
    with pytest.raises(DomainError):
        lib.act(type="move", node_id=a, parent_id=note)  # a note is not a folder
    assert lib.names() == ["Alpha"]


def test_trash_and_restore(lib, service, owner):
    a = lib.act(type="create_folder", title="A").id
    lib.act(type="create_folder", title="B")
    inner = lib.act(type="create_note", parent_id=a, kind="my_note", title="In", markdown="x")
    lib.act(type="trash", node_id=a)
    tree = service.tree(owner, "workspace-a")
    assert [n["title"] for n in tree["nodes"]] == ["B"]
    assert [t["id"] for t in tree["trash"]] == [a]
    assert tree["trash"][0]["notes"] == 1
    assert service.get_note(owner, inner.id)["trashed"] is True
    # A folder with the same name takes the old place; restoring gets a suffixed title.
    lib.act(type="create_folder", title="A")
    lib.act(type="restore", node_id=a)
    assert lib.names() == ["A (2)", "B", "A"]
    assert service.get_note(owner, inner.id)["trashed"] is False
    with pytest.raises(DomainError):
        lib.act(type="restore", node_id=a)  # not in trash any more


def test_restore_into_trashed_parent_goes_to_root(lib):
    a = lib.act(type="create_folder", title="A").id
    n = lib.act(type="create_note", parent_id=a, kind="study_guide", title="N", html=page("N")).id
    lib.act(type="trash", node_id=n)
    lib.act(type="trash", node_id=a)
    result = lib.act(type="restore", node_id=n)
    assert "restored to the top" in result.notice
    assert lib.names() == ["N"]


def test_edits_keep_history(lib, service, owner):
    note = lib.act(type="create_note", kind="my_note", title="Mine", markdown="first")
    second = lib.act(
        type="edit_note",
        note_id=note.id,
        expected_note_revision=note.note_revision,
        markdown="second",
        title="Mine v2",
    )
    current = service.get_note(owner, note.id)
    assert current["content"] == "second"
    assert current["title"] == "Mine v2"
    assert [r["number"] for r in current["revisions"]] == [1, 2]
    old = service.get_note(owner, note.id, note.note_revision)
    assert old["content"] == "first"
    assert second.note_revision != note.note_revision


def test_stale_note_edit_changes_nothing(lib, service, owner):
    note = lib.act(type="create_note", kind="my_note", title="Mine", markdown="first")
    lib.act(
        type="edit_note",
        note_id=note.id,
        expected_note_revision=note.note_revision,
        markdown="second",
    )
    with pytest.raises(DomainError) as err:
        lib.act(
            type="edit_note",
            note_id=note.id,
            expected_note_revision=note.note_revision,
            markdown="other tab",
        )
    assert err.value.code == "stale_revision"
    assert err.value.details["current_note_revision"]
    assert service.get_note(owner, note.id)["content"] == "second"


def test_stale_library_revision_changes_nothing(lib, service, owner):
    a = lib.act(type="create_folder", title="A").id
    old_revision = lib.revision
    lib.act(type="rename", node_id=a, title="B")
    with pytest.raises(DomainError) as err:
        service.apply(
            owner,
            "workspace-a",
            parse_operation({"type": "rename", "node_id": a, "title": "C"}),
            old_revision,
            "stale-1",
        )
    assert err.value.code == "stale_revision"
    assert lib.names() == ["B"]


def test_content_edit_does_not_stale_other_tabs(lib, service, owner):
    note = lib.act(type="create_note", kind="my_note", title="Mine", markdown="first")
    before = lib.revision
    lib.act(
        type="edit_note",
        note_id=note.id,
        expected_note_revision=note.note_revision,
        markdown="second",
    )
    assert lib.revision == before  # a content-only edit leaves the tree revision alone


def test_replay_returns_original_result_before_revision_checks(lib):
    note = lib.act(type="create_note", kind="my_note", title="Mine", markdown="first")
    revision = lib.revision
    op = dict(
        type="edit_note",
        note_id=note.id,
        expected_note_revision=note.note_revision,
        markdown="second",
    )
    first = lib.act(request_id="edit-1", **op)
    lib.revision = revision
    again = lib.act(request_id="edit-1", **op)  # old expected revisions, same request ID
    assert again == first
    with pytest.raises(DomainError) as err:
        lib.act(request_id="edit-1", **{**op, "markdown": "different"})
    assert err.value.code == "request_id_conflict"


def test_assistant_writes_study_guides_but_never_my_notes(lib):
    guide = lib.act(
        actor="assistant", type="create_note", kind="study_guide", title="G", html=page("G")
    )
    lib.act(
        actor="assistant",
        type="edit_note",
        note_id=guide.id,
        expected_note_revision=guide.note_revision,
        html=page("G2"),
    )
    with pytest.raises(DomainError) as err:
        lib.act(actor="assistant", type="create_note", kind="my_note", title="M", markdown="x")
    assert err.value.code == "forbidden"
    mine = lib.act(type="create_note", kind="my_note", title="M", markdown="x")
    for op in (
        dict(
            type="edit_note",
            note_id=mine.id,
            expected_note_revision=mine.note_revision,
            markdown="assistant rewrite",
        ),
        dict(
            type="edit_note",
            note_id=mine.id,
            expected_note_revision=mine.note_revision,
            markdown="sneaky",
            review_id="review-1",
        ),
        dict(type="trash", node_id=mine.id),
    ):
        with pytest.raises(DomainError) as err:
            lib.act(actor="assistant", **op)
        assert err.value.code == "forbidden"
    # The owner accepting a review's polished version is allowed and recorded.
    accepted = lib.act(
        type="edit_note",
        note_id=mine.id,
        expected_note_revision=mine.note_revision,
        markdown="polished",
        review_id="review-1",
    )
    assert accepted.note_revision


def test_other_owner_sees_nothing(lib, service, owner, other_owner):
    note = lib.act(type="create_note", kind="my_note", title="Mine", markdown="x")
    with pytest.raises(DomainError) as err:
        service.get_note(other_owner, note.id)
    assert err.value.code == "not_found"
    with pytest.raises(DomainError):
        service.tree(other_owner, "workspace-a")
    other = Library(service, other_owner, "workspace-b")
    with pytest.raises(DomainError) as err:
        other.act(type="rename", node_id=note.id, title="mine now")
    assert err.value.code == "not_found"


def test_folders_stay_in_one_workspace(db, clock, lib, service, owner):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
            ("workspace-c", owner.owner_id, "Other", clock.now().isoformat()),
        )
    folder = lib.act(type="create_folder", title="Here").id
    there = Library(service, owner, "workspace-c")
    with pytest.raises(DomainError) as err:
        there.act(type="create_folder", parent_id=folder, title="Across")
    assert err.value.code == "not_found"


def test_oversize_and_empty_documents(lib):
    with pytest.raises(DomainError) as err:
        lib.act(type="create_note", kind="study_guide", title="Big", html="x" * (2 * 1024**2 + 1))
    assert err.value.code == "too_large"
    with pytest.raises(DomainError) as err:
        lib.act(type="create_note", kind="my_note", title="Empty", markdown="   ")
    assert err.value.code == "invalid"


def test_concurrent_edits_one_wins(lib, service, owner):
    note = lib.act(type="create_note", kind="my_note", title="Mine", markdown="first")
    outcomes: list[str] = []

    def edit(text: str) -> None:
        try:
            service.apply(
                owner,
                "workspace-a",
                parse_operation(
                    {
                        "type": "edit_note",
                        "note_id": note.id,
                        "expected_note_revision": note.note_revision,
                        "markdown": text,
                    }
                ),
                lib.revision,
                f"tab-{text}",
            )
            outcomes.append("ok")
        except DomainError as exc:
            outcomes.append(exc.code)

    tabs = [threading.Thread(target=edit, args=(t,)) for t in ("one", "two")]
    for t in tabs:
        t.start()
    for t in tabs:
        t.join()
    assert sorted(outcomes) == ["ok", "stale_revision"]
    assert [r["number"] for r in service.get_note(owner, note.id)["revisions"]] == [1, 2]


def test_preparation_job_with_old_input_revision_is_kept_out(db, clock, lib, service, owner):
    note = lib.act(type="create_note", kind="study_guide", title="G", html=page("G"))
    jobs = JobService(db, clock)
    queued = jobs.enqueue(
        owner,
        "workspace-a",
        "study_guide",
        {"note_id": note.id},
        "job-1",
        input_revision=note.note_revision,
    )
    job = jobs.claim("w1")
    lib.act(
        type="edit_note",
        note_id=note.id,
        expected_note_revision=note.note_revision,
        html=page("Owner's edit"),
    )
    published = []
    jobs.finish(
        job,
        "w1",
        {"ok": True},
        publish=lambda conn: published.append(True),
        revision_of=service.note_revision_reader(note.id),
    )
    assert jobs.get(owner, queued.id).state == "failed"
    assert published == []
    assert "Owner's edit" in service.get_note(owner, note.id)["content"]


def test_library_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w"}, headers=HEADERS
        ).json()["id"]
        tree = client.get(f"/api/v1/workspaces/{workspace}/library").json()
        assert tree["nodes"] == []
        made = client.post(
            f"/api/v1/workspaces/{workspace}/library/operations",
            json={
                "operation": {
                    "type": "create_note",
                    "kind": "study_guide",
                    "title": "G",
                    "html": page("G", "<p>Hello</p><script>alert(1)</script>"),
                },
                "expected_revision": tree["revision"],
                "request_id": "op-1",
            },
            headers=HEADERS,
        )
        assert made.status_code == 201, made.text
        result = made.json()
        note = client.get(f"/api/v1/notes/{result['id']}").json()
        assert note["title"] == "G"
        view = client.get(f"/api/v1/notes/{result['id']}/revisions/{note['revision']}/view")
        assert "Hello" in view.text and "<script" not in view.text
        assert "sandbox" in view.headers["content-security-policy"]
        assert view.headers["x-content-type-options"] == "nosniff"
        download = client.get(f"/api/v1/notes/{result['id']}/revisions/{note['revision']}/download")
        assert download.headers["content-disposition"].startswith("attachment")
        assert "<script>" in download.text  # the original is kept for the owner
        assert "sandbox" in download.headers["content-security-policy"]
        stale = client.post(
            f"/api/v1/workspaces/{workspace}/library/operations",
            json={
                "operation": {"type": "create_folder", "title": "F"},
                "expected_revision": tree["revision"],
                "request_id": "op-2",
            },
            headers=HEADERS,
        )
        assert stale.status_code == 409
        assert client.get(f"/api/v1/notes/{result['id']}/revisions/nope/view").status_code == 404


def test_note_references_resolve(db, lib, owner, other_owner):
    from assistant.library.service import note_ref_available

    mine = lib.act(type="create_note", kind="my_note", title="Mine", markdown="x")
    ref = {"kind": "my_note", "id": mine.id, "revision": mine.note_revision}
    with db.read() as conn:
        assert note_ref_available(conn, owner, ref)
        assert not note_ref_available(conn, other_owner, ref)
        assert not note_ref_available(conn, owner, {**ref, "kind": "study_guide"})
        assert not note_ref_available(conn, owner, {**ref, "revision": "invented"})
    lib.act(type="trash", node_id=mine.id)
    with db.read() as conn:
        assert not note_ref_available(conn, owner, ref)
