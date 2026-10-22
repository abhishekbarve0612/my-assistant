import asyncio
import io
import json
import os
import stat
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.config import Settings
from assistant.continuity.service import Bookmark
from assistant.core.clock import FrozenClock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.learning.models import AttemptInput
from assistant.lifecycle import tables
from assistant.lifecycle.backup import RestoreError, create_backup, restore_backup
from assistant.lifecycle.maintenance import startup_checks, sweep_orphan_blobs
from assistant.retrieval.service import RetrievalService
from assistant.sources.models import SourceInput

HEADERS = {"X-Assistant-Request": "1"}
NOTE_HTML = "<h1>Locks</h1><p>A ReentrantLock can be fair or unfair.</p>"
SOURCE_HTML = b"<h1>Monitors</h1><p>Every Java object has an intrinsic monitor lock.</p>"


@pytest.fixture
def app(tmp_path):
    clock = FrozenClock(datetime(2026, 10, 22, 4, 30, tzinfo=UTC))
    return create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def sample(services, ctx):
    """A small complete workspace: a note, a source, an action, an attempt, memory, bookmark."""
    s = services
    workspace = s.workspaces.create(ctx, "Java", "w1")["id"]
    tree = s.library.tree(ctx, workspace)
    note = s.library.apply(
        ctx,
        workspace,
        {"type": "create_note", "kind": "my_note", "title": "Locks", "html": NOTE_HTML},
        tree["revision"],
        "n1",
    )
    source = s.sources.ingest(
        ctx, workspace, SourceInput(kind="html", name="monitors.html", data=SOURCE_HTML), "s1"
    )
    source_ref = {"kind": "source", "id": source.source_id, "revision": source.revision}
    goal = s.coaching.create_goal(ctx, workspace, "Concurrency", False, "g1")
    action = s.coaching.create(
        ctx,
        workspace,
        ActionDraft(
            kind="commitment",
            goal_id=goal["id"],
            title="Read about monitors",
            reason="Asked yesterday",
            minutes=20,
            finish_condition="Explain intrinsic locks",
            smaller_version=None,
            origin_message_id=None,
            refs=[{"kind": "source", "id": source.source_id}],
        ),
        "a1",
    )
    attempt = s.learning.record(
        ctx,
        workspace,
        AttemptInput(
            action_id=action["id"],
            prompt="What is a monitor?",
            answer="Every object has a lock used by synchronized.",
            source_refs=[source_ref],
        ),
        "t1",
    )
    memory = s.memory.remember(
        ctx, "difficulty", "Mixes up monitors and locks", [source_ref], "m1", workspace_id=workspace
    )
    s.continuity.save(
        ctx,
        workspace,
        Bookmark(
            resolved=["Fairness"],
            difficulty=None,
            next_step="Read the monitors page",
            refs=[source_ref],
            revision="",
        ),
        None,
        "b1",
    )
    return {
        "workspace": workspace,
        "note": note.id,
        "source": source.source_id,
        "action": action["id"],
        "attempt": attempt.id,
        "memory": memory["id"],
    }


def count(db: Database, sql: str, *params) -> int:
    with db.read() as conn:
        return conn.execute(sql, params).fetchone()[0]


def memory_state(db: Database, record_id: str) -> str:
    with db.read() as conn:
        row = conn.execute(
            "SELECT state, text FROM memory_records WHERE id = ?", (record_id,)
        ).fetchone()
    assert row["state"] != "forgotten" or row["text"] == ""
    return row["state"]


def run_jobs(services) -> None:
    async def drain():
        while await run_once(services.jobs, HANDLERS, "test-worker"):
            pass

    asyncio.run(drain())


# Every table is accounted for.


def test_every_table_has_a_lifecycle_policy(app):
    with app.state.db.read() as conn:
        names = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert tables.unclassified(names) == set()


# Export


def test_export_holds_the_owners_records_and_files(app, services, ctx, sample):
    job = services.exports.create(ctx, "e1")
    assert services.exports.create(ctx, "e1").id == job.id
    run_jobs(services)
    path = services.exports.path(ctx, job.id)
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
        actions = json.loads(archive.read("data/actions.json"))
        attempts = json.loads(archive.read("data/attempts.json"))
        for name, entry in manifest["files"].items():
            assert entry["sha256"] == tables.sha256(archive.read(name))
    assert manifest["kind"] == "export"
    assert [a["id"] for a in actions] == [sample["action"]]
    assert attempts[0]["id"] == sample["attempt"] and attempts[0]["evidence_type"]
    blobs = {n for n in names if n.startswith("blobs/")}
    assert len(blobs) == 2  # the note revision and the source revision
    for secret in ("auth_sessions", "owner_credentials", "calendar_links", "calendar_events"):
        assert f"data/{secret}.json" not in names
    assert not any("token" in n for n in names)


def test_export_of_another_owner_is_not_found(app, services, ctx, sample):
    job = services.exports.create(ctx, "e1")
    run_jobs(services)
    stranger = OwnerContext(owner_id="someone-else", auth_session_id="x")
    with pytest.raises(DomainError) as err:
        services.exports.path(stranger, job.id)
    assert err.value.code == "not_found"


# Backup and restore


def test_backup_restore_round_trip(app, services, ctx, sample, tmp_path):
    settings = app.state.settings
    archive = create_backup(settings)
    # Damage the live data after the backup was taken.
    with app.state.db.write() as conn:
        conn.execute("DELETE FROM attempts")
        conn.execute("UPDATE actions SET title = 'changed'")
    report = restore_backup(settings, archive)
    assert Path(report["previous_backup"]).exists()

    db = Database(settings.data_dir / "assistant.sqlite3")
    assert count(db, "SELECT COUNT(*) FROM attempts WHERE id = ?", sample["attempt"]) == 1
    with db.read() as conn:
        action = conn.execute(
            "SELECT title, refs_json FROM actions WHERE id = ?", (sample["action"],)
        ).fetchone()
        evidence = conn.execute(
            "SELECT evidence_type, source_refs_json FROM attempts WHERE id = ?",
            (sample["attempt"],),
        ).fetchone()
        revisions = conn.execute(
            "SELECT blob_digest FROM note_revisions WHERE note_id = ?", (sample["note"],)
        ).fetchall()
    assert action["title"] == "Read about monitors"
    assert json.loads(action["refs_json"])[0]["id"] == sample["source"]
    assert json.loads(evidence["source_refs_json"])[0]["id"] == sample["source"]
    assert len(revisions) == 1
    restored = create_app(settings, clock=app.state.clock)
    hits = RetrievalService(restored.state.db, app.state.clock).search(
        ctx, sample["workspace"], "intrinsic monitor"
    )
    assert hits and hits[0].source_id == sample["source"]
    blob = restored.state.services.library.blobs.read(revisions[0]["blob_digest"])
    assert b"ReentrantLock" in blob


def _zip(path: Path, entries: dict[str, bytes], manifest: dict | None = None) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        if manifest is not None:
            archive.writestr("manifest.json", json.dumps(manifest))
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


def test_restore_rejects_path_traversal(app, tmp_path):
    archive = _zip(tmp_path / "evil.zip", {"../outside.txt": b"x"}, {"kind": "backup"})
    with pytest.raises(RestoreError, match="unsafe path"):
        restore_backup(app.state.settings, archive)
    assert not (tmp_path.parent / "outside.txt").exists()


def test_restore_rejects_symlinks(app, tmp_path):
    path = tmp_path / "link.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"kind": "backup"}))
        info = zipfile.ZipInfo("blobs/ab/link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "/etc/passwd")
    with pytest.raises(RestoreError, match="link"):
        restore_backup(app.state.settings, path)


def test_restore_rejects_tampering_missing_blobs_and_unknown_schema(app, services, ctx, sample):
    settings = app.state.settings
    good = create_backup(settings)
    with zipfile.ZipFile(good) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(entries.pop("manifest.json"))
    work = settings.data_dir / "scratch"
    work.mkdir()

    tampered = dict(entries)
    tampered["database.sqlite3"] = entries["database.sqlite3"] + b"x"
    with pytest.raises(RestoreError, match="hash"):
        restore_backup(settings, _zip(work / "t.zip", tampered, manifest))

    missing_blob = {k: v for k, v in entries.items() if not k.startswith("blobs/")}
    trimmed = {
        **manifest,
        "files": {k: v for k, v in manifest["files"].items() if not k.startswith("blobs/")},
    }
    with pytest.raises(RestoreError, match="missing blob"):
        restore_backup(settings, _zip(work / "m.zip", missing_blob, trimmed))

    future = {**manifest, "schema_versions": [*manifest["schema_versions"], 9999]}
    with pytest.raises(RestoreError, match="schema"):
        restore_backup(settings, _zip(work / "s.zip", entries, future))
    # Nothing was replaced by any of the refused archives.
    assert count(app.state.db, "SELECT COUNT(*) FROM actions") == 1


# Deletion


def test_deleting_a_source_removes_retrieval_and_invalidates_derived(app, services, ctx, sample):
    db = app.state.db
    retrieval = RetrievalService(db, app.state.clock)
    assert retrieval.search(ctx, sample["workspace"], "intrinsic monitor")
    with db.read() as conn:
        digest = conn.execute(
            "SELECT blob_digest FROM source_revisions WHERE source_id = ?", (sample["source"],)
        ).fetchone()[0]

    result = services.deletions.apply(ctx, "source", sample["source"], "d1")
    assert services.deletions.apply(ctx, "source", sample["source"], "d1") == result

    assert retrieval.search(ctx, sample["workspace"], "intrinsic monitor") == []
    assert count(db, "SELECT COUNT(*) FROM source_chunks") == 0
    assert count(db, "SELECT COUNT(*) FROM sources WHERE id = ?", sample["source"]) == 0
    assert not services.library.blobs.exists(digest)
    action = services.coaching.get_action(ctx, sample["action"])
    assert action["refs"] == [{"kind": "source", "id": sample["source"], "unavailable": True}]
    assert memory_state(app.state.db, sample["memory"]) == "forgotten"
    bookmark = services.continuity.resume(ctx, sample["workspace"])
    assert [r["status"] for r in bookmark.refs] == ["unavailable"]
    assert result["forgotten_memory"] == [sample["memory"]]
    assert "exports" in " ".join(result["not_erased"])  # copies outside the database
    with pytest.raises(DomainError) as err:
        services.deletions.apply(ctx, "source", sample["source"], "d2")
    assert err.value.code == "not_found"


def test_deleting_a_note_erases_its_revisions(app, services, ctx, sample):
    db = app.state.db
    services.deletions.apply(ctx, "note", sample["note"], "d1")
    assert count(db, "SELECT COUNT(*) FROM note_revisions WHERE note_id = ?", sample["note"]) == 0
    assert count(db, "SELECT COUNT(*) FROM note_chunks") == 0
    assert count(db, "SELECT COUNT(*) FROM library_nodes WHERE id = ?", sample["note"]) == 0
    assert RetrievalService(db, app.state.clock).search(ctx, sample["workspace"], "fair") == []
    assert services.library.tree(ctx, sample["workspace"])["nodes"] == []


def test_a_cancelled_job_cannot_resurrect_deleted_material(app, services, ctx, sample):
    job = services.jobs.enqueue(
        ctx, sample["workspace"], "test.rewrite", {"note_id": sample["note"]}, "j1"
    )
    services.deletions.apply(ctx, "note", sample["note"], "d1")
    assert services.jobs.get(ctx, job.id).state == "cancelled"
    claimed = services.jobs.claim("w1")
    assert claimed is None  # nothing left to run
    assert (
        count(app.state.db, "SELECT COUNT(*) FROM library_nodes WHERE id = ?", sample["note"]) == 0
    )


def test_deleting_a_workspace_keeps_only_the_money_ledger(app, services, ctx, sample):
    db = app.state.db
    session = services.study_sessions.current(ctx)
    with db.write() as conn:
        conn.execute(
            "INSERT INTO budget_reservations (id, owner_id, study_session_id, local_day,"
            " request_id, purpose, held_microusd, charged_microusd, state, created_at)"
            " VALUES ('r1', ?, ?, '2026-10-22', 'rq', 'turn', 10, 10, 'observed', 'now')",
            (ctx.owner_id, session),
        )
    result = services.deletions.apply(ctx, "workspace", sample["workspace"], "d1")
    with db.read() as conn:
        for name in tables.workspace_tables(conn):
            left = conn.execute(
                f"SELECT COUNT(*) FROM {name} WHERE workspace_id = ?", (sample["workspace"],)
            ).fetchone()[0]
            assert left == 0, name
        assert conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM source_chunks").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM budget_reservations").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert result["removed"]["workspaces"] == 1


def test_forgetting_a_reflection_forgets_what_came_from_it(app, services, ctx, sample):
    reflection = services.mentor.reflect(ctx, "Work felt heavy today", "r1")
    memory = services.memory.remember(
        ctx,
        "note",
        "Gets drained by long meetings",
        [{"kind": "reflection", "id": reflection.id}],
        "m2",
        personal=True,
    )
    services.deletions.apply(ctx, "reflection", reflection.id, "d1")
    assert count(app.state.db, "SELECT COUNT(*) FROM reflections") == 0
    assert memory_state(app.state.db, memory["id"]) == "forgotten"


def test_deletion_rejects_unknown_kinds_and_other_owners(app, services, ctx, sample):
    with pytest.raises(DomainError) as err:
        services.deletions.apply(ctx, "galaxy", "x", "d1")
    assert err.value.code == "invalid"
    stranger = OwnerContext(owner_id="someone-else", auth_session_id="x")
    with pytest.raises(DomainError) as err:
        services.deletions.apply(stranger, "note", sample["note"], "d2")
    assert err.value.code in {"not_found", "unauthenticated"}


# Maintenance


def test_orphan_blobs_go_after_seven_days(app, services, ctx, sample):
    blobs = services.library.blobs
    old = blobs.put(b"orphan from last month")
    new = blobs.put(b"orphan from today")
    month_ago = time.time() - 30 * 86400
    os.utime(blobs.root / old[:2] / old[2:], (month_ago, month_ago))
    now = datetime.fromtimestamp(time.time(), UTC)
    removed = sweep_orphan_blobs(app.state.db, blobs, now)
    assert removed == [old]
    assert blobs.exists(new)
    with app.state.db.read() as conn:
        for (digest,) in conn.execute("SELECT blob_digest FROM note_revisions"):
            assert blobs.exists(digest)


def test_startup_checks_report_missing_blobs(app, services, ctx, sample):
    report = startup_checks(app.state.db, services.library.blobs, app.state.settings)
    assert report["ok"] is True
    assert report["fts5"] is True
    with app.state.db.read() as conn:
        digest = conn.execute("SELECT blob_digest FROM note_revisions").fetchone()[0]
    (services.library.blobs.root / digest[:2] / digest[2:]).unlink()
    report = startup_checks(app.state.db, services.library.blobs, app.state.settings)
    assert report["ok"] is False
    assert report["missing_blobs"] == [digest]


# Routes


def test_lifecycle_routes(app, services, ctx, sample):
    with TestClient(app) as client:
        made = client.post("/api/v1/exports", json={"request_id": "e1"}, headers=HEADERS)
        assert made.status_code == 202
        run_jobs(services)
        download = client.get(f"/api/v1/exports/{made.json()['id']}/download")
        assert download.status_code == 200
        assert zipfile.ZipFile(io.BytesIO(download.content)).read("manifest.json")
        gone = client.post(
            "/api/v1/deletions",
            json={"target_kind": "note", "target_id": sample["note"], "request_id": "d1"},
            headers=HEADERS,
        )
        assert gone.status_code == 200
        assert gone.json()["target_id"] == sample["note"]
