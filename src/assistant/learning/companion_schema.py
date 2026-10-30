"""Additive companion schema, separate from the historical migration text."""

MIGRATIONS = [
    (
        1220,
        """
CREATE TABLE learning_activity_runs (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    topic_id TEXT REFERENCES map_nodes(id) ON DELETE SET NULL,
    thread_id TEXT REFERENCES threads(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES learn_sessions(id) ON DELETE CASCADE,
    checkpoint_id TEXT,
    spec_json TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'ready',
    revision INTEGER NOT NULL DEFAULT 1,
    hints INTEGER NOT NULL DEFAULT 0,
    revealed INTEGER NOT NULL DEFAULT 0,
    attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL,
    feedback_id TEXT REFERENCES attempt_feedback(id) ON DELETE SET NULL,
    outcome TEXT,
    review_state TEXT NOT NULL DEFAULT 'none',
    problem TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX learning_activity_scope ON learning_activity_runs(owner_id, workspace_id, topic_id);
CREATE TABLE learning_activity_events (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    run_id TEXT NOT NULL REFERENCES learning_activity_runs(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    action TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(run_id, sequence)
);
CREATE TABLE learning_task_exposures (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    task_family TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    exposure TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(owner_id, task_family, variant_id, fingerprint, exposure)
);
CREATE TABLE attempt_contexts (
    attempt_id TEXT PRIMARY KEY REFERENCES attempts(id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    topic_id TEXT REFERENCES map_nodes(id) ON DELETE SET NULL,
    activity_run_id TEXT REFERENCES learning_activity_runs(id) ON DELETE CASCADE,
    assistance TEXT NOT NULL,
    assessment TEXT NOT NULL,
    task_family TEXT NOT NULL DEFAULT '',
    variant_id TEXT NOT NULL DEFAULT '',
    reviewed INTEGER NOT NULL DEFAULT 0,
    outcome TEXT,
    feedback_id TEXT REFERENCES attempt_feedback(id) ON DELETE SET NULL,
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    submitted_at TEXT NOT NULL
);
CREATE INDEX attempt_context_topic ON attempt_contexts(owner_id, topic_id, submitted_at)
""",
    ),
    (
        1230,
        """
ALTER TABLE learn_sessions ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
ALTER TABLE learn_sessions ADD COLUMN checkpoint_id TEXT;
ALTER TABLE learn_checks ADD COLUMN attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL;
ALTER TABLE learn_checks ADD COLUMN checkpoint_id TEXT;
CREATE UNIQUE INDEX learn_check_attempt ON learn_checks(attempt_id) WHERE attempt_id IS NOT NULL;
CREATE UNIQUE INDEX learn_check_checkpoint ON learn_checks(checkpoint_id)
 WHERE checkpoint_id IS NOT NULL;
CREATE TABLE stuck_episodes (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
    topic_id TEXT REFERENCES map_nodes(id) ON DELETE SET NULL,
    message TEXT NOT NULL,
    reason TEXT NOT NULL,
    reason_confirmed INTEGER NOT NULL DEFAULT 0,
    return_step TEXT,
    intervention TEXT,
    failed_interventions INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'active',
    outcome TEXT,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE stuck_events (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    episode_id TEXT NOT NULL REFERENCES stuck_episodes(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    action TEXT NOT NULL,
    value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(episode_id, revision)
)
""",
    ),
]
