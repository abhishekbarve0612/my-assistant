import os
import shutil
import sqlite3
from datetime import UTC, datetime

import pytest

from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database
from assistant.core.migrations import migrate
from assistant.library.blobs import BlobStore

# Tests never reach a local Ollama; embedding tests pass a fake embedder.
os.environ.setdefault("ASSISTANT_EMBEDDINGS_MODEL", "off")
# A developer's phone host, provider keys and live mode are not test configuration.
# Explicit _env_file arguments in settings-specific tests still work.
Settings.model_config["env_file"] = None


@pytest.fixture(scope="session")
def migrated_template(tmp_path_factory) -> str:
    """The schema, built once. Building it from the 70-odd migrations took about 0.35 s, and
    almost every test starts from a fresh database."""
    folder = tmp_path_factory.mktemp("template")
    built = Database(folder / "built.sqlite3")
    migrate(built)
    template = folder / "template.sqlite3"
    source, target = sqlite3.connect(built.path), sqlite3.connect(template)
    try:
        source.backup(target)
    finally:
        source.close()
        target.close()
    return str(template)


@pytest.fixture(autouse=True)
def start_from_the_migrated_schema(request, monkeypatch, migrated_template):
    """A new Database file starts as a copy of the migrated schema, so migrate() has nothing
    left to do. Tests of the migrations themselves opt out with @pytest.mark.fresh_database."""
    if request.node.get_closest_marker("fresh_database"):
        return
    original = Database.__init__

    def init(self, path):
        original(self, path)
        if not self.path.exists():
            shutil.copyfile(migrated_template, self.path)

    monkeypatch.setattr(Database, "__init__", init)


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock(datetime(2026, 10, 22, 4, 30, tzinfo=UTC))


@pytest.fixture
def db(tmp_path) -> Database:
    database = Database(tmp_path / "assistant.sqlite3")
    migrate(database)
    return database


@pytest.fixture
def blobs(tmp_path) -> BlobStore:
    return BlobStore(tmp_path / "blobs")


def _owner(db: Database, clock: FrozenClock, owner_id: str, workspace_id: str) -> OwnerContext:
    now = clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO owners (id, display_name, timezone, created_at) VALUES (?, ?, ?, ?)",
            (owner_id, owner_id, "Asia/Kolkata", now),
        )
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
            (workspace_id, owner_id, "Workspace", now),
        )
    return OwnerContext(owner_id=owner_id, auth_session_id=f"session-{owner_id}")


@pytest.fixture
def owner(db, clock) -> OwnerContext:
    return _owner(db, clock, "owner-a", "workspace-a")


@pytest.fixture
def other_owner(db, clock) -> OwnerContext:
    return _owner(db, clock, "owner-b", "workspace-b")
