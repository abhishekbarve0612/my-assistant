"""The session engine's tables (focused-assistant plan 2.3).

A run is one guided session in a thread (kind "drill" today); its steps are kept by the
server, one at a time, with the owner's answer and how it was marked.
"""

MIGRATIONS = [
    (
        1430,
        """
        CREATE TABLE engine_runs (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('active', 'done', 'ended')),
            subject TEXT NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            config_json TEXT NOT NULL DEFAULT '{}',
            summary_json TEXT,
            created_at TEXT NOT NULL,
            ended_at TEXT
        );
        CREATE INDEX engine_runs_thread ON engine_runs(thread_id, kind, state);
        CREATE TABLE engine_steps (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES engine_runs(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            position INTEGER NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('pending', 'asked', 'graded', 'skipped')),
            prompt TEXT NOT NULL,
            expected_json TEXT NOT NULL,
            answer TEXT,
            result TEXT,
            feedback TEXT,
            missed_json TEXT,
            hints INTEGER NOT NULL DEFAULT 0,
            attempt_id TEXT,
            graded_at TEXT,
            UNIQUE (run_id, position)
        )
        """,
    ),
]
