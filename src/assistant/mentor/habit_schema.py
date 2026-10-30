"""Personal, workspace-owned experiment history and append-only self-reports."""

MIGRATIONS = [
    (
        1280,
        """
    CREATE TABLE habit_experiments (
        id TEXT PRIMARY KEY,
        owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
        personal INTEGER NOT NULL DEFAULT 1 CHECK (personal = 1),
        title TEXT NOT NULL, cue TEXT NOT NULL, action TEXT NOT NULL,
        obstacle TEXT NOT NULL, smaller_action TEXT NOT NULL,
        review_on TEXT, support_mode TEXT NOT NULL
            CHECK (support_mode IN ('listen','perspective','plan')),
        practice_id TEXT REFERENCES personal_practices(id) ON DELETE SET NULL,
        action_id TEXT REFERENCES actions(id) ON DELETE SET NULL,
        base_id TEXT REFERENCES habit_experiments(id) ON DELETE SET NULL,
        base_revision INTEGER,
        superseded_by TEXT REFERENCES habit_experiments(id) ON DELETE SET NULL,
        state TEXT NOT NULL CHECK (state IN (
            'proposed','active','paused','dropped','completed','dismissed'
        )),
        revision INTEGER NOT NULL CHECK (revision >= 1),
        reminder_json TEXT, active_since TEXT, signal_mark INTEGER NOT NULL DEFAULT 0,
        audit_json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    CREATE INDEX habit_experiments_scope ON habit_experiments(owner_id, workspace_id);
    CREATE TABLE habit_checkins (
        id TEXT PRIMARY KEY,
        owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        experiment_id TEXT NOT NULL REFERENCES habit_experiments(id) ON DELETE CASCADE,
        experiment_revision INTEGER NOT NULL CHECK (experiment_revision >= 1),
        outcome TEXT NOT NULL CHECK (outcome IN ('done','smaller','skipped','blocked')),
        note TEXT, local_date TEXT NOT NULL, timezone TEXT NOT NULL,
        personal INTEGER NOT NULL DEFAULT 1 CHECK (personal = 1),
        self_report INTEGER NOT NULL DEFAULT 1 CHECK (self_report = 1),
        request_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (owner_id, request_id)
    );
    CREATE INDEX habit_checkins_scope ON habit_checkins(owner_id, experiment_id, created_at);
    """,
    )
]
