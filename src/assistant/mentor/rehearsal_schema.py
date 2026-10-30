"""Simulation ownership and transcript links; no duplicate message text."""

MIGRATIONS = [
    (
        1290,
        """
ALTER TABLE threads ADD COLUMN simulation INTEGER NOT NULL DEFAULT 0 CHECK (simulation IN (0,1));
CREATE TABLE communication_rehearsals (
 id TEXT PRIMARY KEY,
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 thread_id TEXT NOT NULL UNIQUE REFERENCES threads(id) ON DELETE CASCADE,
 continuation_of TEXT REFERENCES communication_rehearsals(id) ON DELETE SET NULL,
 simulation INTEGER NOT NULL DEFAULT 1 CHECK (simulation=1),
 situation TEXT NOT NULL, desired_behavior TEXT NOT NULL, counterpart_role TEXT NOT NULL,
 intensity TEXT NOT NULL, support_mode TEXT NOT NULL,
 state TEXT NOT NULL CHECK (state IN ('active','paused','debriefing','finished','ended')),
 revision INTEGER NOT NULL DEFAULT 1 CHECK (revision>=1),
 completed_turns INTEGER NOT NULL DEFAULT 0 CHECK (completed_turns BETWEEN 0 AND 6),
 debrief_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX communication_rehearsals_owner ON communication_rehearsals(owner_id,workspace_id);
CREATE TABLE communication_rehearsal_turns (
 id TEXT PRIMARY KEY,
 owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
 workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
 rehearsal_id TEXT NOT NULL REFERENCES communication_rehearsals(id) ON DELETE CASCADE,
 turn_id TEXT NOT NULL UNIQUE REFERENCES turns(id) ON DELETE CASCADE,
 user_message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
 assistant_message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
 request_id TEXT NOT NULL, accepted_revision INTEGER NOT NULL,
 state TEXT NOT NULL CHECK (state IN ('accepted','completed','stopped','failed')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 UNIQUE (rehearsal_id,accepted_revision), UNIQUE(owner_id,request_id)
);
""",
    )
]
