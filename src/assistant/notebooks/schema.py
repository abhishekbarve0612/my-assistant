"""Notebook state shares the Library's ownership and revision lifecycle."""

MIGRATIONS = [
    (
        1460,
        """
CREATE TABLE notebooks (root_id TEXT PRIMARY KEY REFERENCES library_nodes(id) ON DELETE CASCADE,
owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE, workspace_id TEXT NOT NULL
REFERENCES workspaces(id) ON DELETE CASCADE, is_unfiled INTEGER NOT NULL DEFAULT 0, created_at
TEXT NOT NULL);
CREATE UNIQUE INDEX notebooks_unfiled ON notebooks(workspace_id) WHERE is_unfiled=1;
CREATE TABLE notebook_pages (note_id TEXT PRIMARY KEY REFERENCES library_nodes(id) ON DELETE
CASCADE, owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE, workspace_id TEXT NOT
NULL REFERENCES workspaces(id) ON DELETE CASCADE, original_ref_json TEXT, created_at TEXT NOT
NULL);
CREATE TABLE notebook_documents (note_revision TEXT PRIMARY KEY REFERENCES note_revisions(id) ON
DELETE CASCADE, note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE, owner_id
TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE, workspace_id TEXT NOT NULL REFERENCES
workspaces(id) ON DELETE CASCADE, schema_version INTEGER NOT NULL, blob_digest TEXT NOT NULL,
document_hash TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE notebook_checkpoints (id TEXT PRIMARY KEY, page_id TEXT NOT NULL, owner_id TEXT NOT
NULL REFERENCES owners(id) ON DELETE CASCADE, workspace_id TEXT NOT NULL REFERENCES
workspaces(id) ON DELETE CASCADE, revision INTEGER NOT NULL, blob_digest TEXT NOT NULL,
document_hash TEXT NOT NULL, base_note_revision TEXT, parent_id TEXT, device_id TEXT NOT NULL,
created_at TEXT NOT NULL, UNIQUE(owner_id,workspace_id,page_id,revision));
CREATE TABLE notebook_drafts (page_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES
owners(id) ON DELETE CASCADE, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE
CASCADE, checkpoint_id TEXT NOT NULL REFERENCES notebook_checkpoints(id), revision INTEGER NOT
NULL, expected_note_revision TEXT, parent_id TEXT, device_id TEXT NOT NULL, updated_at TEXT NOT
NULL);
CREATE TABLE notebook_assistance (id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES
owners(id) ON DELETE CASCADE, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE
CASCADE, page_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE, note_revision
TEXT NOT NULL, action TEXT NOT NULL, snapshot_blob_digest TEXT NOT NULL, result_blob_digest
TEXT, target_json TEXT NOT NULL, source_manifest_json TEXT NOT NULL, coverage_json TEXT NOT NULL
DEFAULT '{}', state TEXT NOT NULL, accepted_json TEXT NOT NULL DEFAULT '[]', dismissed_json TEXT
NOT NULL DEFAULT '[]', residual_hash TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
created_at TEXT NOT NULL);
CREATE TABLE notebook_assistance_events (id TEXT PRIMARY KEY, assistance_id TEXT NOT NULL
REFERENCES notebook_assistance(id) ON DELETE CASCADE, owner_id TEXT NOT NULL REFERENCES
owners(id) ON DELETE CASCADE, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE
CASCADE, page_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE, action TEXT NOT
NULL, patch_ids_json TEXT NOT NULL, before_hash TEXT NOT NULL, after_hash TEXT NOT NULL,
note_revision TEXT, created_at TEXT NOT NULL);
""",
    ),
    (
        1470,
        """
CREATE TABLE notebook_study_guides (job_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES
owners(id) ON DELETE CASCADE, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE
CASCADE, page_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE, note_revision
TEXT NOT NULL, page_source_id TEXT NOT NULL, request_id TEXT NOT NULL, created_at TEXT NOT NULL,
UNIQUE(owner_id, request_id));
CREATE INDEX notebook_study_guides_page ON notebook_study_guides(owner_id, page_id);
""",
    ),
]
