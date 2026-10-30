MIGRATIONS = [
    (
        1250,
        """
CREATE TABLE teaching_boards (
 id TEXT PRIMARY KEY,
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
 topic_id TEXT REFERENCES map_nodes(id) ON DELETE SET NULL,
 activity_run_id TEXT REFERENCES learning_activity_runs(id) ON DELETE SET NULL,
 checkpoint_id TEXT,
 scene_json TEXT NOT NULL, step INTEGER NOT NULL DEFAULT 0,
 exposed_through INTEGER NOT NULL DEFAULT 0, marks_json TEXT NOT NULL DEFAULT '{}',
 revision INTEGER NOT NULL DEFAULT 1, unavailable INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX teaching_boards_scope ON teaching_boards(owner_id,workspace_id,thread_id);
CREATE TABLE teaching_board_events (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 board_id TEXT NOT NULL REFERENCES teaching_boards(id) ON DELETE CASCADE,
 sequence INTEGER NOT NULL, action TEXT NOT NULL, payload_json TEXT NOT NULL,
 created_at TEXT NOT NULL,
 UNIQUE(board_id,sequence)
);
""",
    )
]
