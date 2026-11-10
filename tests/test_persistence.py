import sqlite3

import pytest

from assistant.core.db import Database, UnsupportedSchemaError
from assistant.core.migrations import LATEST_VERSION, migrate
from assistant.core.provenance import link, links_from


def test_migration_replay_is_idempotent(db):
    migrate(db)
    migrate(db)
    with db.read() as conn:
        version = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
    assert version == LATEST_VERSION


def test_wal_and_foreign_keys_are_on(db):
    with db.read() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_foreign_keys_reject_a_missing_workspace(db, owner, clock):
    with pytest.raises(sqlite3.IntegrityError), db.write() as conn:
        conn.execute(
            "INSERT INTO threads (id, owner_id, workspace_id, title, created_at)"
            " VALUES ('t1', ?, 'no-such-workspace', 'x', ?)",
            (owner.owner_id, clock.now().isoformat()),
        )


def test_failed_write_rolls_back(db, owner, clock):
    with pytest.raises(RuntimeError), db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES ('w2', ?, 'x', ?)",
            (owner.owner_id, clock.now().isoformat()),
        )
        raise RuntimeError("boom")
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM workspaces WHERE id = 'w2'").fetchone()[0] == 0


def test_restart_opens_the_same_data(tmp_path, owner, db):
    reopened = Database(db.path)
    migrate(reopened)
    with reopened.read() as conn:
        assert conn.execute("SELECT id FROM owners").fetchall()[0][0] == "owner-a"


def test_unsupported_schema_version_fails_clearly(db):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO schema_version (version, applied_at) VALUES (?, 'later')",
            (LATEST_VERSION + 1,),
        )
    with pytest.raises(UnsupportedSchemaError):
        migrate(db)
    # Nothing was reset: the owner table is still there.
    with db.read() as conn:
        conn.execute("SELECT COUNT(*) FROM owners").fetchone()


def test_provenance_links_are_owner_scoped(db, owner, other_owner, clock):
    with db.write() as conn:
        link(conn, owner, ("action", "a1"), ("message", "m1"), "proposed_in", clock)
    with db.read() as conn:
        assert [row["to_id"] for row in links_from(conn, owner, ("action", "a1"))] == ["m1"]
        assert links_from(conn, other_owner, ("action", "a1")) == []


@pytest.mark.fresh_database
def test_a_missing_lower_step_still_runs(tmp_path, monkeypatch):
    """Workstreams own separate version ranges, so steps can land out of order."""
    from assistant.core import migrations

    database = Database(tmp_path / "gap.sqlite3")
    migrate(database)
    late = (LATEST_VERSION + 100, "CREATE TABLE late_step (id TEXT)")
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, late])
    migrate(database)
    early = (LATEST_VERSION + 50, "CREATE TABLE early_step (id TEXT)")
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, early])
    migrate(database)
    with database.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM early_step").fetchone()[0] == 0
