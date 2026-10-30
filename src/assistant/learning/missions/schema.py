MIGRATIONS = [
    (
        1260,
        """
CREATE TABLE learning_mission_runs (
 id TEXT PRIMARY KEY,
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 thread_id TEXT REFERENCES threads(id) ON DELETE CASCADE,
 catalog_id TEXT NOT NULL, catalog_version INTEGER NOT NULL,
 spec_json TEXT NOT NULL, checkpoint_id TEXT,
 activity_run_id TEXT,
 state TEXT NOT NULL DEFAULT 'active' CHECK(state IN ('active','paused','completed','ended')),
 revision INTEGER NOT NULL DEFAULT 1, unavailable INTEGER NOT NULL DEFAULT 0,
 history_json TEXT NOT NULL DEFAULT '[]', selected_next_step TEXT,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX learning_mission_runs_scope ON learning_mission_runs(owner_id,workspace_id,thread_id);
CREATE TABLE learning_mission_events (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 run_id TEXT NOT NULL REFERENCES learning_mission_runs(id) ON DELETE CASCADE,
 sequence INTEGER NOT NULL, action TEXT NOT NULL,
 payload_json TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(run_id,sequence)
);
CREATE TABLE learning_mission_activities (
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 run_id TEXT NOT NULL REFERENCES learning_mission_runs(id) ON DELETE CASCADE,
 checkpoint_id TEXT NOT NULL,
 activity_run_id TEXT NOT NULL UNIQUE REFERENCES learning_activity_runs(id) ON DELETE CASCADE,
 attempt_id TEXT UNIQUE REFERENCES attempts(id) ON DELETE SET NULL,
 PRIMARY KEY(run_id,checkpoint_id)
);
""",
    )
]
