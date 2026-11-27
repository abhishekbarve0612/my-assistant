MIGRATIONS = [
    (
        1530,
        """
        CREATE TABLE study_vaults (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            nonce TEXT NOT NULL,
            ciphertext TEXT NOT NULL,
            recovery_salt TEXT NOT NULL,
            wrapped_key_nonce TEXT NOT NULL,
            wrapped_key TEXT NOT NULL,
            recovery_confirmed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        1540,
        """
        CREATE TABLE study_mail_links (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            state TEXT NOT NULL CHECK (state IN ('pending', 'connected', 'needs_reconnect')),
            oauth_state TEXT,
            code_verifier TEXT,
            connected_at TEXT,
            updated_at TEXT NOT NULL
        );
        """,
    ),
]
