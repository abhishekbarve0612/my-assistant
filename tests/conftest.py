import os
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
