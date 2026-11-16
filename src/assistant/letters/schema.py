"""Letters' tables (docs/superpowers/specs/2026-11-12-letters-design.md).

A letter is one exchange: his writing, the replies, and anything the replies prepared. The
cast of correspondents is shared across letters. Drafts are the server's copy of what he is
still writing, so a restart or a lost connection never loses words.

Nothing outside this module reads these tables: letters read other records, never the
other way round.
"""

MIGRATIONS = [
    (
        1450,
        """
        CREATE TABLE correspondents (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            signature TEXT NOT NULL,
            style TEXT NOT NULL,
            notices TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'resting')),
            letters INTEGER NOT NULL DEFAULT 0,
            signals_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            last_used_at TEXT NOT NULL
        );
        CREATE INDEX correspondents_owner ON correspondents(owner_id, state, last_used_at);
        CREATE TABLE letters (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            subject TEXT NOT NULL DEFAULT '',
            subject_by TEXT NOT NULL DEFAULT 'excerpt'
                CHECK (subject_by IN ('excerpt', 'assistant', 'owner')),
            state TEXT NOT NULL DEFAULT 'ongoing' CHECK (state IN ('ongoing', 'wrapped')),
            private INTEGER NOT NULL DEFAULT 0,
            correspondent_id TEXT REFERENCES correspondents(id) ON DELETE SET NULL,
            reply_state TEXT NOT NULL DEFAULT 'idle'
                CHECK (reply_state IN ('idle', 'writing', 'held', 'failed')),
            reply_job_id TEXT,
            reply_error TEXT,
            hold_until TEXT,
            read_seq INTEGER NOT NULL DEFAULT 0,
            revision INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_message_at TEXT NOT NULL,
            wrapped_at TEXT
        );
        CREATE INDEX letters_owner ON letters(owner_id, state, last_message_at);
        CREATE TABLE letter_messages (
            id TEXT PRIMARY KEY,
            letter_id TEXT NOT NULL REFERENCES letters(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            seq INTEGER NOT NULL,
            author TEXT NOT NULL CHECK (author IN ('owner', 'assistant')),
            body TEXT NOT NULL,
            correspondent_id TEXT REFERENCES correspondents(id) ON DELETE SET NULL,
            signature TEXT,
            wording TEXT CHECK (wording IN ('model', 'care', 'demo', 'follow_up')),
            reading_json TEXT,
            note TEXT,
            model TEXT,
            signal TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (letter_id, seq)
        );
        CREATE INDEX letter_messages_owner ON letter_messages(owner_id, created_at);
        CREATE TABLE letter_proposals (
            id TEXT PRIMARY KEY,
            letter_id TEXT NOT NULL REFERENCES letters(id) ON DELETE CASCADE,
            message_id TEXT NOT NULL REFERENCES letter_messages(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            position INTEGER NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            items_json TEXT NOT NULL DEFAULT '[]',
            minutes INTEGER,
            due TEXT NOT NULL DEFAULT 'none',
            state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'used', 'dismissed')),
            result_json TEXT,
            created_at TEXT NOT NULL,
            decided_at TEXT,
            UNIQUE (message_id, position)
        );
        CREATE INDEX letter_proposals_owner ON letter_proposals(owner_id, state);
        CREATE TABLE letter_drafts (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            slot TEXT NOT NULL,
            body TEXT NOT NULL,
            revision INTEGER NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, slot)
        )
        """,
    ),
    (
        1480,
        """
        CREATE TABLE letter_commitments (
            action_id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            letter_id TEXT NOT NULL REFERENCES letters(id) ON DELETE CASCADE,
            proposal_id TEXT NOT NULL,
            title TEXT NOT NULL,
            due_at TEXT,
            accepted_at TEXT NOT NULL,
            outcome TEXT CHECK (outcome IN ('done', 'partly', 'skipped')),
            words TEXT NOT NULL DEFAULT '',
            checked_at TEXT,
            follow_up_at TEXT,
            follow_up_message_id TEXT
        );
        CREATE INDEX letter_commitments_owner ON letter_commitments(owner_id, outcome, due_at);
        CREATE TABLE letter_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            follow_ups INTEGER NOT NULL DEFAULT 1,
            telegram INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        );
        INSERT OR IGNORE INTO letter_commitments
            (action_id, owner_id, letter_id, proposal_id, title, due_at, accepted_at)
        SELECT a.id, p.owner_id, p.letter_id, p.id, a.title, a.due_at,
               COALESCE(p.decided_at, p.created_at)
        FROM letter_proposals p
        JOIN json_each(json_extract(p.result_json, '$.action_ids')) j
        JOIN actions a ON a.id = j.value AND a.owner_id = p.owner_id
        WHERE p.state = 'used' AND p.kind IN ('next_step', 'small_plan')
            AND p.result_json IS NOT NULL;
        """,
    ),
    (
        1490,
        """
        ALTER TABLE correspondents ADD COLUMN voice TEXT;
        UPDATE correspondents SET voice = (
            SELECT CASE ((r.n - 1) % 5)
                WHEN 0 THEN 'bm_george' WHEN 1 THEN 'af_heart' WHEN 2 THEN 'am_michael'
                WHEN 3 THEN 'bf_emma' ELSE 'af_bella' END
            FROM (SELECT id, ROW_NUMBER() OVER (PARTITION BY owner_id ORDER BY created_at, id)
                  AS n FROM correspondents) r
            WHERE r.id = correspondents.id
        );
        """,
    ),
]
