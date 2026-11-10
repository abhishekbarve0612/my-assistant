"""The stored request and reply of each model call in a chat turn (foundations step 0.3)."""

MIGRATIONS = [
    (
        1410,
        """
        CREATE TABLE turn_traces (
            call_id TEXT PRIMARY KEY REFERENCES turn_calls(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
            round INTEGER NOT NULL,
            model TEXT NOT NULL,
            tier TEXT NOT NULL,
            request_z BLOB NOT NULL,
            reply_z BLOB NOT NULL,
            request_chars INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX turn_traces_turn ON turn_traces(turn_id, round);
        CREATE INDEX turn_traces_age ON turn_traces(created_at)
        """,
    ),
]
