"""Audit records and transactional invalidation of derived conversation feedback."""

MIGRATIONS = [
    (
        1400,
        """
CREATE TABLE audit_runs (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 study_session_id TEXT REFERENCES study_sessions(id), state TEXT NOT NULL,
 version TEXT NOT NULL, scope_json TEXT NOT NULL, rescan INTEGER NOT NULL DEFAULT 0,
 cap_microusd INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '',
 total_turns INTEGER NOT NULL DEFAULT 0, total_units INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, read_at TEXT
);
CREATE UNIQUE INDEX audit_one_active ON audit_runs(owner_id) WHERE state IN ('queued','running');
CREATE TABLE audit_sources (
 thread_id TEXT PRIMARY KEY REFERENCES threads(id) ON DELETE CASCADE,
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 generation INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE audit_units (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 run_id TEXT NOT NULL REFERENCES audit_runs(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
 generation INTEGER NOT NULL, position INTEGER NOT NULL, turns_json TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'pending', job_id TEXT, version TEXT NOT NULL,
 UNIQUE(run_id,position)
);
CREATE INDEX audit_units_run ON audit_units(run_id,state,position);
CREATE TABLE audit_coverage (
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
 turn_id TEXT PRIMARY KEY REFERENCES turns(id) ON DELETE CASCADE,
 generation INTEGER NOT NULL, version TEXT NOT NULL, completed_at TEXT NOT NULL
);
CREATE TABLE audit_findings (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
 run_id TEXT NOT NULL REFERENCES audit_runs(id) ON DELETE CASCADE,
 anchor_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
 bucket TEXT NOT NULL, group_key TEXT NOT NULL, data_json TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 UNIQUE(owner_id,anchor_id,bucket)
);
CREATE INDEX audit_findings_scope ON audit_findings(owner_id,workspace_id,group_key);
CREATE TABLE audit_reviews (
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 group_key TEXT NOT NULL, bucket TEXT NOT NULL, state TEXT NOT NULL,
 PRIMARY KEY(owner_id,workspace_id,group_key,bucket)
);
CREATE TABLE audit_charges (
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 run_id TEXT NOT NULL REFERENCES audit_runs(id) ON DELETE CASCADE,
 reservation_id TEXT PRIMARY KEY REFERENCES budget_reservations(id)
);
CREATE TRIGGER audit_message_edit AFTER UPDATE OF text, actions_json, state ON messages
WHEN (OLD.text IS NOT NEW.text OR OLD.actions_json IS NOT NEW.actions_json
 OR OLD.state IS NOT NEW.state)
AND (EXISTS(SELECT 1 FROM audit_coverage WHERE turn_id=OLD.turn_id)
 OR EXISTS(SELECT 1 FROM audit_units u,json_each(u.turns_json) v WHERE v.value=OLD.turn_id))
BEGIN
 UPDATE audit_sources SET generation=generation+1 WHERE thread_id=NEW.thread_id;
 DELETE FROM audit_findings WHERE thread_id=NEW.thread_id;
 DELETE FROM audit_coverage WHERE thread_id=NEW.thread_id;
END;
CREATE TRIGGER audit_message_delete BEFORE DELETE ON messages
BEGIN
 UPDATE audit_sources SET generation=generation+1 WHERE thread_id=OLD.thread_id;
 DELETE FROM audit_findings WHERE thread_id=OLD.thread_id;
 DELETE FROM audit_coverage WHERE thread_id=OLD.thread_id;
END;
""",
    )
]

MIGRATIONS.append(
    (
        1401,
        """
ALTER TABLE audit_reviews ADD COLUMN anchors_json TEXT NOT NULL DEFAULT '[]';
""",
    )
)
