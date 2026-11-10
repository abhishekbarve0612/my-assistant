"""Study modes and study rules (focused-assistant plan, study modes step).

A thread has a mode (what the chat is for right now); a turn remembers the mode it ran in.
Study rules are short standing instructions the owner wrote ("don't explain up front"): they
belong to a workspace, and a thread may carry its own list instead (`rules_override`).
"""

MIGRATIONS = [
    (
        1420,
        """
        ALTER TABLE threads ADD COLUMN mode TEXT NOT NULL DEFAULT 'chat';
        ALTER TABLE threads ADD COLUMN rules_override INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE turns ADD COLUMN mode TEXT NOT NULL DEFAULT 'chat';
        CREATE TABLE study_rules (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            thread_id TEXT REFERENCES threads(id) ON DELETE CASCADE,
            position INTEGER NOT NULL,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX study_rules_scope
            ON study_rules(owner_id, workspace_id, thread_id, position)
        """,
    ),
]
