"""Upgrade the schemas independently used by main, companion and Gemini voice."""

import pytest

from assistant.core.clock import stamp
from assistant.core.db import Database
from assistant.core.migrations import MIGRATIONS, _statements, migrate
from assistant.voice.settings import VoiceSettings

VOICE_SQL = "ALTER TABLE voice_settings ADD COLUMN live_mode TEXT NOT NULL DEFAULT 'rich'"


def legacy_database(db, branch, clock):
    versions = [(v, sql) for v, sql in MIGRATIONS if v < 1220]
    if branch == "companion":
        versions = [(v, sql) for v, sql in MIGRATIONS if v != 1300 and sql.strip() != VOICE_SQL]
    elif branch == "gemini":
        versions.append((1220, VOICE_SQL))
    with db.write() as conn:
        conn.execute(
            "CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        for version, sql in sorted(versions):
            for statement in _statements(sql):
                conn.execute(statement)
            conn.execute("INSERT INTO schema_version VALUES (?,?)", (version, stamp(clock.now())))
        conn.execute(
            "INSERT INTO owners(id,display_name,timezone,created_at)"
            " VALUES ('sentinel','Synthetic owner','Asia/Kolkata',?)",
            (stamp(clock.now()),),
        )
        conn.execute(
            "INSERT INTO voice_settings(owner_id,updated_at) VALUES ('sentinel',?)",
            (stamp(clock.now()),),
        )
        conn.execute("UPDATE voice_settings SET speed=1.25 WHERE owner_id='sentinel'")
        if branch == "gemini":
            conn.execute(
                "UPDATE voice_settings SET live_mode='conversational' WHERE owner_id='sentinel'"
            )


def test_consolidated_migration_numbers_are_unique():
    versions = [version for version, _ in MIGRATIONS]
    assert len(versions) == len(set(versions))


@pytest.mark.fresh_database
@pytest.mark.parametrize("branch", ["fresh", "main", "companion", "gemini"])
def test_upgrade_preserves_both_feature_families_and_owner_settings(tmp_path, clock, branch):
    from assistant.core.contracts import OwnerContext

    db = Database(tmp_path / "synthetic.sqlite3")
    if branch != "fresh":
        legacy_database(db, branch, clock)
    migrate(db)
    migrate(db)
    with db.read() as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {
            "learning_activity_runs",
            "attempt_contexts",
            "communication_rehearsals",
            "habit_experiments",
            "teaching_boards",
            "learning_mission_runs",
            "note_learning_overlays",
        } <= tables
        versions = [r[0] for r in conn.execute("SELECT version FROM schema_version")]
        assert sorted(versions) == sorted(v for v, _ in MIGRATIONS)
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    if branch != "fresh":
        ctx = OwnerContext(owner_id="sentinel", auth_session_id="test")
        settings = VoiceSettings(db, clock).get(ctx)
        assert settings["speed"] == 1.25
        assert settings["live_mode"] == ("conversational" if branch == "gemini" else "rich")


@pytest.mark.fresh_database
def test_unrecognized_collision_shape_fails_without_changing_legacy_data(tmp_path, clock):
    from assistant.core.db import UnsupportedSchemaError

    db = Database(tmp_path / "unknown.sqlite3")
    legacy_database(db, "main", clock)
    with db.write() as conn:
        conn.execute("INSERT INTO schema_version VALUES (1220,'synthetic legacy marker')")
    with pytest.raises(UnsupportedSchemaError, match="unrecognized shape"):
        migrate(db)
    with db.read() as conn:
        assert conn.execute("SELECT count(*) FROM owners").fetchone()[0] == 1
        assert (
            conn.execute("SELECT applied_at FROM schema_version WHERE version=1220").fetchone()[0]
            == "synthetic legacy marker"
        )
        assert not conn.execute("SELECT 1 FROM schema_version WHERE version=1300").fetchone()
