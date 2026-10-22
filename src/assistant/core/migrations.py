"""Schema migrations. Each step runs once, in order, inside one transaction.

Later plan tasks append their own steps; a step is never edited after it ships.
Parallel workstreams own separate version ranges (see docs/build/workstreams.md), so a
database can be missing a lower version than its highest one: every unapplied step runs,
in version order.
"""

from assistant.core.db import Database, UnsupportedSchemaError

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE owners (
            id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            timezone TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE auth_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            revoked_at TEXT
        );
        CREATE TABLE study_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            started_at TEXT NOT NULL,
            last_foreground_at TEXT NOT NULL,
            closed_at TEXT
        );
        CREATE INDEX study_sessions_open ON study_sessions(owner_id, closed_at);
        CREATE TABLE workspaces (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            archived_at TEXT
        );
        CREATE INDEX workspaces_owner ON workspaces(owner_id);
        CREATE TABLE threads (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'tutor',
            created_at TEXT NOT NULL
        );
        CREATE INDEX threads_scope ON threads(owner_id, workspace_id);
        CREATE TABLE operation_receipts (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            request_id TEXT NOT NULL,
            operation TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, request_id)
        );
        CREATE TABLE provenance_links (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            from_kind TEXT NOT NULL,
            from_id TEXT NOT NULL,
            to_kind TEXT NOT NULL,
            to_id TEXT NOT NULL,
            relation TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX provenance_from ON provenance_links(owner_id, from_kind, from_id);
        CREATE INDEX provenance_to ON provenance_links(owner_id, to_kind, to_id);
        """,
    ),
    (
        2,
        """
        CREATE TABLE owner_credentials (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            passphrase_hash TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE login_failures (
            id INTEGER PRIMARY KEY,
            failed_at TEXT NOT NULL
        );
        CREATE TABLE owner_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            directness TEXT NOT NULL,
            initiative TEXT NOT NULL,
            detail TEXT NOT NULL,
            language TEXT NOT NULL,
            timezone TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        3,
        """
        CREATE TABLE budget_policies (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            session_limit_microusd INTEGER NOT NULL CHECK (session_limit_microusd > 0),
            day_limit_microusd INTEGER NOT NULL CHECK (day_limit_microusd > 0),
            updated_at TEXT NOT NULL
        );
        CREATE TABLE budget_reservations (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            study_session_id TEXT NOT NULL REFERENCES study_sessions(id),
            local_day TEXT NOT NULL,
            request_id TEXT NOT NULL,
            purpose TEXT NOT NULL,
            held_microusd INTEGER NOT NULL CHECK (held_microusd >= 0),
            charged_microusd INTEGER NOT NULL CHECK (charged_microusd >= 0),
            actual_microusd INTEGER,
            state TEXT NOT NULL CHECK (state IN ('held', 'observed', 'missing', 'released')),
            price_as_of TEXT,
            usage_json TEXT,
            created_at TEXT NOT NULL,
            reconciled_at TEXT,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX budget_reservations_day ON budget_reservations(owner_id, local_day);
        CREATE INDEX budget_reservations_session
            ON budget_reservations(owner_id, study_session_id);
        CREATE TABLE budget_discrepancies (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            reservation_id TEXT NOT NULL REFERENCES budget_reservations(id),
            held_microusd INTEGER NOT NULL,
            actual_microusd INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            acknowledged_at TEXT
        );
        """,
    ),
    (
        4,
        """
        CREATE TABLE jobs (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            request_id TEXT NOT NULL,
            input_revision TEXT,
            study_session_id TEXT REFERENCES study_sessions(id),
            origin_turn_id TEXT,
            reservation_id TEXT REFERENCES budget_reservations(id),
            state TEXT NOT NULL CHECK (state IN (
                'queued', 'running', 'succeeded', 'failed', 'cancelled', 'needs_reconciliation'
            )),
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 2,
            lease_owner TEXT,
            lease_expires_at TEXT,
            dispatched_at TEXT,
            result_json TEXT,
            error_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX jobs_queue ON jobs(state, created_at);
        CREATE INDEX jobs_owner ON jobs(owner_id, workspace_id);
        """,
    ),
    # Workstream B (200-299): the library.
    (
        200,
        """
        CREATE TABLE library_trees (
            workspace_id TEXT PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            revision TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE library_nodes (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            parent_id TEXT REFERENCES library_nodes(id),
            kind TEXT NOT NULL CHECK (kind IN ('folder', 'study_guide', 'my_note')),
            title TEXT NOT NULL,
            name_key TEXT NOT NULL,
            position INTEGER NOT NULL,
            current_revision_id TEXT,
            trashed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX library_nodes_children
            ON library_nodes(owner_id, workspace_id, parent_id, position);
        CREATE TABLE note_revisions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE,
            number INTEGER NOT NULL,
            title TEXT NOT NULL,
            format TEXT NOT NULL CHECK (format IN ('html', 'markdown')),
            blob_digest TEXT NOT NULL,
            size INTEGER NOT NULL,
            author TEXT NOT NULL CHECK (author IN ('owner', 'assistant')),
            review_id TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (note_id, number)
        );
        """,
    ),
]

LATEST_VERSION = max(version for version, _ in MIGRATIONS)


def migrate(db: Database) -> None:
    with db.write() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            " version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_version")}
        unknown = applied - {version for version, _ in MIGRATIONS}
        if unknown:
            raise UnsupportedSchemaError(
                f"database has schema steps {sorted(unknown)} that this app does not know"
            )
        for version, sql in sorted(MIGRATIONS):
            if version in applied:
                continue
            for statement in _statements(sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, datetime('now'))",
                (version,),
            )


def _statements(sql: str) -> list[str]:
    # executescript() would commit our transaction, so split and run statements one by one.
    return [s.strip() for s in sql.split(";") if s.strip()]
