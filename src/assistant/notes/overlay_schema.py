"""Exact-revision anchor manifests and separate personal teaching marks."""

MIGRATIONS = [
    (
        1240,
        """
CREATE TABLE note_revision_manifests (
    id TEXT PRIMARY KEY REFERENCES note_revisions(id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE,
    complete INTEGER NOT NULL,
    manifest_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE note_learning_overlays (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE,
    revision_id TEXT NOT NULL REFERENCES note_revisions(id) ON DELETE CASCADE,
    anchor_key TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    supporting_refs_json TEXT NOT NULL,
    dependency_ids_json TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'proposed',
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX note_overlays_revision ON note_learning_overlays(owner_id, note_id, revision_id)
""",
    )
]
