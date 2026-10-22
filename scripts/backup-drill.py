"""Backup and restore drill against a throwaway data directory.

    uv run python scripts/backup-drill.py

Creates a workspace with a note (a stored file) and an action, backs it up with the CLI,
changes the live data, restores with the CLI, and checks the original records came back.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.config import Settings


def cli(*args: str, env: dict) -> str:
    done = subprocess.run(
        [sys.executable, "-m", "assistant", *args], env=env, capture_output=True, text=True
    )
    if done.returncode != 0:
        sys.exit(f"`assistant {' '.join(args)}` failed:\n{done.stderr}")
    return done.stdout


def main() -> None:
    data_dir = Path(tempfile.mkdtemp(prefix="assistant-drill-")) / "data"
    env = {**os.environ, "ASSISTANT_DATA_DIR": str(data_dir), "ASSISTANT_PROVIDER_MODE": "demo"}
    settings = Settings(data_dir=data_dir, provider_mode="demo")
    app = create_app(settings)
    s = app.state.services
    ctx = s.identity.local_context()
    workspace = s.workspaces.create(ctx, "Drill", "drill-w")["id"]
    tree = s.library.tree(ctx, workspace)
    s.library.apply(
        ctx,
        workspace,
        {"type": "create_note", "kind": "my_note", "title": "Drill", "html": "<p>kept</p>"},
        tree["revision"],
        "drill-n",
    )
    draft = ActionDraft(
        kind="todo", goal_id=None, title="Survive a restore", reason="drill", minutes=5,
        finish_condition="It comes back", smaller_version=None, origin_message_id=None, refs=[],
    )  # fmt: skip
    action = s.coaching.create(ctx, workspace, draft, "drill-a")

    archive = cli("backup", env=env).strip()
    print(f"backup: {archive}")
    with app.state.db.write() as conn:
        conn.execute("UPDATE actions SET title = 'changed after backup'")
    print(cli("restore", archive, env=env).strip())

    restored = create_app(settings)
    with restored.state.db.read() as conn:
        title = conn.execute("SELECT title FROM actions WHERE id = ?", (action["id"],)).fetchone()
        digest = conn.execute("SELECT blob_digest FROM note_revisions").fetchone()[0]
    assert title[0] == "Survive a restore", title[0]
    assert b"kept" in restored.state.services.library.blobs.read(digest)
    report = restored.state.health
    assert report["ok"], report
    print(f"drill passed in {data_dir} (safe to delete)")


if __name__ == "__main__":
    main()
