"""Additive memory evidence and stale-summary fencing (companion foundation C1)."""

MIGRATIONS = [
    (
        1270,
        """
        ALTER TABLE memory_records ADD COLUMN basis TEXT NOT NULL DEFAULT 'legacy_unknown'
            CHECK (basis IN ('owner_statement', 'observed_attempts',
                'assistant_hypothesis', 'legacy_unknown'));
        ALTER TABLE memory_records ADD COLUMN review_after TEXT;
        ALTER TABLE memory_records ADD COLUMN last_confirmed_at TEXT;
        ALTER TABLE memory_records ADD COLUMN thread_id TEXT
            REFERENCES threads(id) ON DELETE SET NULL;
        ALTER TABLE memory_records ADD COLUMN message_id TEXT;
        ALTER TABLE memory_proposals ADD COLUMN basis TEXT NOT NULL DEFAULT 'legacy_unknown'
            CHECK (basis IN ('owner_statement', 'observed_attempts',
                'assistant_hypothesis', 'legacy_unknown'));
        ALTER TABLE memory_proposals ADD COLUMN review_after TEXT;
        ALTER TABLE memory_proposals ADD COLUMN last_confirmed_at TEXT;
        ALTER TABLE memory_proposals ADD COLUMN refs_json TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE memory_proposals ADD COLUMN update_record_id TEXT
            REFERENCES memory_records(id) ON DELETE SET NULL;
        ALTER TABLE memory_proposals ADD COLUMN expected_revision TEXT;
        ALTER TABLE threads ADD COLUMN memory_epoch INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE threads ADD COLUMN memory_invalidated_upto INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE thread_summaries ADD COLUMN memory_epoch INTEGER NOT NULL DEFAULT 0
        """,
    ),
]
