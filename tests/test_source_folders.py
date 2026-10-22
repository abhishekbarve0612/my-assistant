import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import web_notes_tree as tree
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS, JobRuntime
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.sources.folders import FolderScanner, enqueue_due_scans
from assistant.sources.service import SCAN_JOB, SourceService

FIXTURES = Path(__file__).parent / "fixtures" / "sources"
HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def sources(db, clock, blobs, tmp_path) -> SourceService:
    return SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")


@pytest.fixture
def scanner(db, clock, blobs) -> FolderScanner:
    return FolderScanner(db, clock, blobs)


@pytest.fixture
def plain(tmp_path) -> Path:
    root = tmp_path / "plain"
    (root / "java").mkdir(parents=True)
    shutil.copy(FIXTURES / "guide.html", root / "java" / "guide.html")
    shutil.copy(FIXTURES / "notes.md", root / "heaps.md")
    shutil.copy(FIXTURES / "plain.txt", root / "maps.txt")
    shutil.copy(FIXTURES / "digital.pdf", root / "search.pdf")
    (root / ".hidden.md").write_text("# Hidden\nnot indexed")
    (root / "image.png").write_bytes(b"\x89PNG")
    return root


def revisions(db, folder_id: str) -> dict[str, str]:
    with db.read() as conn:
        rows = conn.execute(
            "SELECT folder_key, current_revision_id FROM sources"
            " WHERE folder_id = ? AND state = 'active'",
            (folder_id,),
        ).fetchall()
    return {r["folder_key"]: r["current_revision_id"] for r in rows}


def test_plain_folder_scan_and_rescan(sources, scanner, db, owner, plain):
    folder_row = sources.add_folder(owner, str(plain), "plain", "f1")
    folder = sources.get_folder(owner, folder_row["id"])
    before = tree.snapshot(plain)
    first = scanner.scan(owner, folder)
    assert (first.added, first.changed, first.removed) == (4, 0, 0)
    indexed = revisions(db, folder.id)
    assert sorted(indexed) == ["heaps.md", "java/guide.html", "maps.txt", "search.pdf"]

    # Edit one file: only it gets a new revision.
    (plain / "maps.txt").write_text("Maps changed: ConcurrentHashMap uses CAS.")
    second = scanner.scan(owner, folder)
    assert (second.added, second.changed, second.removed) == (0, 1, 0)
    after = revisions(db, folder.id)
    assert after["maps.txt"] != indexed["maps.txt"]
    assert {k: v for k, v in after.items() if k != "maps.txt"} == {
        k: v for k, v in indexed.items() if k != "maps.txt"
    }

    # Delete one: its chunks leave search, the rest stay.
    (plain / "heaps.md").unlink()
    third = scanner.scan(owner, folder)
    assert (third.added, third.changed, third.removed) == (0, 0, 1)
    assert "heaps.md" not in revisions(db, folder.id)

    # Nothing in the folder was written by any scan (other than the test's own edits).
    now = tree.snapshot(plain)
    for path in ("java/guide.html", "search.pdf"):
        assert now[path] == before[path]


def test_symlink_outside_is_skipped(sources, scanner, db, owner, plain, tmp_path):
    outside = tmp_path / "private.md"
    outside.write_text("# Private\nnot for the assistant")
    (plain / "linked.md").symlink_to(outside)
    (tmp_path / "elsewhere").mkdir()
    (plain / "linked-dir").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    folder = sources.get_folder(owner, sources.add_folder(owner, str(plain), "plain", "f1")["id"])
    report = scanner.scan(owner, folder)
    assert {"path": "linked.md", "reason": "outside_folder"} in report.skipped
    assert {"path": "linked-dir", "reason": "symlinked_folder"} in report.skipped
    assert "linked.md" not in revisions(db, folder.id)


def test_unreadable_files_are_reported_and_the_rest_indexed(sources, scanner, db, owner, plain):
    shutil.copy(FIXTURES / "encrypted.pdf", plain / "locked.pdf")
    (plain / "blank.txt").write_text("   ")
    folder = sources.get_folder(owner, sources.add_folder(owner, str(plain), "plain", "f1")["id"])
    report = scanner.scan(owner, folder)
    reasons = {s["path"]: s["reason"] for s in report.skipped}
    assert reasons == {"locked.pdf": "invalid", "blank.txt": "invalid"}
    assert report.added == 4


def test_web_notes_folder(sources, scanner, db, owner, tmp_path):
    root = tree.build(tmp_path / "notes")
    before = tree.snapshot(root)
    folder = sources.get_folder(
        owner, sources.add_folder(owner, str(root), "web_notes", "f1")["id"]
    )
    report = scanner.scan(owner, folder)
    assert report.added == 3
    assert {s["reason"] for s in report.skipped} == {
        "trash",
        "history",
        "generated_copy",
        "not_in_catalog",
    }
    indexed = revisions(db, folder.id)
    assert sorted(indexed) == sorted([tree.BINARY, tree.TWO_POINTERS, tree.HEAPS])
    with db.read() as conn:
        row = conn.execute(
            "SELECT name, origin_json FROM sources WHERE folder_key = ?", (tree.BINARY,)
        ).fetchone()
    assert row["name"] == "Binary Search"
    assert '"hierarchy": ["DSA", "Searching"]' in row["origin_json"]

    (root / "Library" / "content" / "dsa" / "heaps.html").write_text(tree.page("Heaps", "New."))
    again = scanner.scan(owner, folder)
    assert (again.added, again.changed, again.removed) == (0, 1, 0)
    assert revisions(db, folder.id)[tree.BINARY] == indexed[tree.BINARY]
    edited = "Library/content/dsa/heaps.html"
    after = tree.snapshot(root)
    assert {k: v for k, v in after.items() if k != edited} == {
        k: v for k, v in before.items() if k != edited
    }


def test_broken_catalog_changes_nothing(sources, scanner, db, owner, tmp_path):
    root = tree.build(tmp_path / "notes")
    folder = sources.get_folder(
        owner, sources.add_folder(owner, str(root), "web_notes", "f1")["id"]
    )
    scanner.scan(owner, folder)
    indexed = revisions(db, folder.id)
    (root / "Library" / "catalog.json").write_text("{broken")
    report = scanner.scan(owner, folder)
    assert report.removed == 0 and report.skipped[0]["reason"] == "invalid_catalog"
    assert revisions(db, folder.id) == indexed


async def test_cancelled_scan_keeps_previous_revisions(sources, scanner, db, clock, owner, plain):
    folder = sources.get_folder(owner, sources.add_folder(owner, str(plain), "plain", "f1")["id"])
    scanner.scan(owner, folder)
    indexed = revisions(db, folder.id)
    (plain / "maps.txt").write_text("Changed while scanning.")
    (plain / "heaps.md").unlink()

    jobs = JobService(db, clock)
    job = sources.request_scan(owner, folder.id, "scan-1")
    claimed = jobs.claim("w1")
    handler = HANDLERS[SCAN_JOB]
    result = await handler.run(claimed, JobRuntime(jobs, claimed, "w1"))
    jobs.cancel(owner, job.id)  # the owner cancels before the scan records anything
    finished = jobs.finish(claimed, "w1", result, publish=handler.publish(claimed, result))
    assert finished.state == "cancelled"
    assert revisions(db, folder.id) == indexed


async def test_scan_job_runs_through_the_worker(sources, db, clock, owner, plain, tmp_path):
    folder_id = sources.add_folder(owner, str(plain), "plain", "f1")["id"]
    job = sources.request_scan(owner, folder_id, "scan-1")
    assert sources.list_folder(owner, folder_id)["status"] == "scanning"
    assert await run_once(JobService(db, clock), HANDLERS, "w1")
    done = JobService(db, clock).get(owner, job.id)
    assert done.state == "succeeded", done.error
    assert done.result["report"]["added"] == 4
    listed = sources.list_folder(owner, folder_id)
    assert listed["status"] == "ok" and listed["last_report"]["added"] == 4


def test_removing_a_folder_deactivates_its_sources(sources, scanner, db, owner, plain):
    folder = sources.get_folder(owner, sources.add_folder(owner, str(plain), "plain", "f1")["id"])
    scanner.scan(owner, folder)
    sources.remove_folder(owner, folder.id, "rm1")
    assert revisions(db, folder.id) == {}
    assert sources.list_sources(owner, "workspace-a") == []
    assert sources.list_folders(owner) == []
    assert scanner.scan(owner, folder).added == 0  # a late scan records nothing


def test_folder_paths_are_checked(sources, owner, other_owner, plain, tmp_path):
    for path, kind in [
        ("relative/path", "plain"),
        (str(tmp_path / "missing"), "plain"),
        (str(plain), "web_notes"),  # no Library/catalog.json
        (str(tmp_path / "appdata" / ".."), "plain"),  # holds the app's data
        (str(plain), "secret"),
    ]:
        (tmp_path / "appdata").mkdir(exist_ok=True)
        with pytest.raises(DomainError) as err:
            sources.add_folder(owner, path, kind, f"bad-{path}-{kind}")
        assert err.value.code == "invalid", path
    sources.add_folder(owner, str(plain), "plain", "ok")
    with pytest.raises(DomainError) as err:
        sources.add_folder(owner, str(plain / "java" / ".."), "plain", "dup")
    assert err.value.code == "conflict"
    assert sources.list_folders(other_owner) == []
    with pytest.raises(DomainError):
        sources.request_scan(other_owner, sources.list_folders(owner)[0]["id"], "x")


def test_folders_link_to_chosen_workspaces(sources, scanner, db, clock, owner, plain):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
            ("workspace-c", owner.owner_id, "Other", clock.now().isoformat()),
        )
    folder_id = sources.add_folder(owner, str(plain), "plain", "f1", workspace_ids=["workspace-c"])[
        "id"
    ]
    scanner.scan(owner, sources.get_folder(owner, folder_id))
    assert sources.list_sources(owner, "workspace-a") == []
    assert len(sources.list_sources(owner, "workspace-c")) == 4


def test_due_scans_are_queued_once(sources, db, clock, owner, plain):
    folder_id = sources.add_folder(owner, str(plain), "plain", "f1", scan_interval_s=300)["id"]
    first = enqueue_due_scans(db, clock)
    assert [j.payload["folder_id"] for j in first] == [folder_id]
    assert enqueue_due_scans(db, clock) == []  # already queued
    jobs = JobService(db, clock)
    job = jobs.claim("w1")
    jobs.finish(job, "w1", {}, publish=lambda conn: conn.execute(
        "UPDATE source_folders SET last_scan_at = ?", (clock.now().isoformat(),)
    ))  # fmt: skip
    assert enqueue_due_scans(db, clock) == []  # scanned just now
    clock.advance(seconds=301)
    assert len(enqueue_due_scans(db, clock)) == 1


def test_folder_routes(tmp_path, plain):
    data_dir = tmp_path / "appdata"
    app = create_app(Settings(data_dir=data_dir, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        made = client.post(
            "/api/v1/source-folders",
            json={"path": str(plain), "kind": "plain", "request_id": "f1"},
            headers=HEADERS,
        )
        assert made.status_code == 201, made.text
        folder = made.json()
        assert folder["status"] == "scanning" and folder["workspace_ids"] is None
        again = client.post(
            "/api/v1/source-folders",
            json={"path": str(plain), "kind": "plain", "request_id": "f1"},
            headers=HEADERS,
        )
        assert again.json()["id"] == folder["id"]  # a retried add is the same folder
        missing = client.post(
            "/api/v1/source-folders",
            json={"path": str(tmp_path / "nope"), "kind": "plain", "request_id": "f2"},
            headers=HEADERS,
        )
        assert missing.status_code == 422
        scan = client.post(
            f"/api/v1/source-folders/{folder['id']}/scan",
            json={"request_id": "s1"},
            headers=HEADERS,
        )
        assert scan.status_code == 202 and scan.json()["state"] == "queued"
        assert [f["id"] for f in client.get("/api/v1/source-folders").json()["items"]] == [
            folder["id"]
        ]
        gone = client.request(
            "DELETE",
            f"/api/v1/source-folders/{folder['id']}",
            json={"request_id": "d1"},
            headers=HEADERS,
        )
        assert gone.json() == {"ok": True}
        assert client.get("/api/v1/source-folders").json()["items"] == []
