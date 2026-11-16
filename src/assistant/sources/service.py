"""Sources: one-off uploads and the owner's read-only source folders.

Each source has immutable revisions. A revision keeps the original bytes as a blob and
its extracted chunks in SQLite; the source's current revision decides what is searched.
Re-ingesting identical content changes nothing, and a changed source gets a new
revision without touching any other source. Old revisions stay readable for citations
until explicitly deleted.

An upload belongs to one workspace and is identified by its name there, so uploading a
newer copy of the same file adds a revision. Folder sources belong to the owner's folder
and are searchable from every workspace the folder is linked to (all, by default).

Folder paths are set only by the owner through the settings routes. Neither a model nor
any other request can name a path to read.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.service import Job, JobService
from assistant.library.blobs import BlobStore
from assistant.sources import ocr
from assistant.sources.docx import docx_to_html
from assistant.sources.html import chunk_sections, extract_html, extract_markdown, extract_text
from assistant.sources.models import (
    EXTRACTION_VERSION,
    FOLDER_KINDS,
    MAX_DOCUMENT_BYTES,
    MAX_UPLOAD_BYTES,
    SOURCE_KINDS,
    Chunk,
    IngestionResult,
    SourceFolder,
    SourceInput,
)
from assistant.sources.pdf import extract_pdf

SCAN_JOB = "source_folder.scan"
DEFAULT_SCAN_INTERVAL_S = 300
MAX_NAME = 300
_EXTENSIONS = {
    ".html": "html",
    ".htm": "html",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".vtt": "text",
    ".srt": "text",
    ".pdf": "pdf",
    ".docx": "docx",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
}


def kind_for(name: str) -> str | None:
    return _EXTENSIONS.get(Path(name).suffix.lower())


def extract(kind: str, data: bytes, *, web: bool = False) -> list[Chunk]:
    """Size checks, then extraction and chunking. Raises a clear DomainError on refusal.

    `web` marks a page saved from the web: only its main content is read (sources/web.py).
    """
    if kind not in SOURCE_KINDS:  # a Word file arrives here already converted to HTML
        raise DomainError("invalid", "Use an HTML, Markdown, text, PDF, or Word (.docx) file.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DomainError("too_large", "A source file must be 10 MiB or smaller.")
    if kind != "pdf" and len(data) > MAX_DOCUMENT_BYTES:
        raise DomainError(
            "too_large", "An HTML, Markdown, or text document must be 2 MiB or smaller."
        )
    if not data.strip():
        raise DomainError("invalid", "This document is empty.")
    if kind == "html":
        return chunk_sections(extract_html(data, web=web))
    extractor = {
        "markdown": extract_markdown,
        "text": extract_text,
        "pdf": extract_pdf,
    }[kind]
    return chunk_sections(extractor(data))


@dataclass(frozen=True)
class Prepared:
    """A document read and extracted outside any transaction, ready to record."""

    content_hash: str
    blob_digest: str
    size: int
    chunks: list[Chunk]


def is_web(origin: dict) -> bool:
    """A page that came from the web (a saved URL or a browser capture) and still has its
    menus and sidebars, as opposed to the owner's own file or HTML already cleaned in the
    browser."""
    if origin.get("cleaned"):
        return False
    return origin.get("kind") == "url" or origin.get("type") == "capture"


def stored_kind(kind: str) -> str:
    """The kind a source is recorded as: a Word file is kept as the HTML it converts to, and a
    photographed page as the text recognised in it."""
    return {"docx": "html", "image": "text"}.get(kind, kind)


def prepare(blobs: BlobStore, kind: str, data: bytes, *, web: bool = False) -> Prepared:
    # The hash is of the file as given, so an unchanged Word file is recognised as unchanged.
    content_hash = hashlib.sha256(data).hexdigest()
    if kind == "docx":
        data = docx_to_html(data)
    elif kind == "image":
        data = ocr.image_text(data)
    kind = stored_kind(kind)
    chunks = extract(kind, data, web=web)
    # The blob goes in before the metadata that refers to it.
    digest = blobs.put(data)
    return Prepared(content_hash, digest, len(data), chunks)


def record_revision(
    conn: sqlite3.Connection, ctx: OwnerContext, source_id: str, prepared: Prepared, now: str
) -> str:
    """Add a revision with its chunks and make it the source's current one."""
    number = conn.execute(
        "SELECT COALESCE(MAX(number), 0) + 1 FROM source_revisions WHERE source_id = ?",
        (source_id,),
    ).fetchone()[0]
    revision_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO source_revisions (id, owner_id, source_id, number, content_hash,"
        " blob_digest, size, extraction_version, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            revision_id,
            ctx.owner_id,
            source_id,
            number,
            prepared.content_hash,
            prepared.blob_digest,
            prepared.size,
            EXTRACTION_VERSION,
            now,
        ),
    )
    conn.executemany(
        "INSERT INTO source_chunks (owner_id, source_id, revision_id, location_id, heading,"
        " text, page, ordinal) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (ctx.owner_id, source_id, revision_id, c.location_id, c.heading, c.text, c.page,
             c.ordinal)
            for c in prepared.chunks
        ],
    )  # fmt: skip
    # The search index changes in the same transaction as the chunks it covers.
    for index in ("source_chunks_fts", "source_chunks_tri"):
        conn.execute(
            f"INSERT INTO {index} (rowid, heading, text)"
            " SELECT id, heading, text FROM source_chunks WHERE revision_id = ?",
            (revision_id,),
        )
    conn.execute(
        "UPDATE sources SET current_revision_id = ?, state = 'active', updated_at = ? WHERE id = ?",
        (revision_id, now, source_id),
    )
    return revision_id


def current_hash(conn: sqlite3.Connection, source_id: str) -> str | None:
    row = conn.execute(
        "SELECT r.content_hash FROM sources s JOIN source_revisions r"
        " ON r.id = s.current_revision_id WHERE s.id = ?",
        (source_id,),
    ).fetchone()
    return row["content_hash"] if row else None


class SourceService:
    def import_receipt(self, ctx: OwnerContext, workspace_id: str, request_id: str) -> dict | None:
        """Confirm a committed upload without resending its bytes or fetching a URL again."""
        with self.db.read() as conn:
            _workspace(conn, ctx, workspace_id)
            row = conn.execute(
                "SELECT r.result_json FROM operation_receipts r JOIN sources s"
                " ON s.id = json_extract(r.result_json, '$.source_id')"
                " WHERE r.owner_id = ? AND r.request_id = ? AND r.operation = 'source.ingest'"
                " AND s.owner_id = ? AND s.workspace_id = ? AND s.state = 'active'",
                (ctx.owner_id, request_id, ctx.owner_id, workspace_id),
            ).fetchone()
        return json.loads(row["result_json"]) if row else None

    def __init__(
        self,
        db: Database,
        clock: Clock,
        blobs: BlobStore,
        jobs: JobService | None = None,
        data_dir: Path | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.blobs = blobs
        self.jobs = jobs or JobService(db, clock)
        # The app's own data never sits inside a folder it reads, nor the reverse.
        self.data_dir = Path(data_dir or db.path.parent).resolve()

    # Uploads and pasted text

    def ingest(
        self, ctx: OwnerContext, workspace_id: str, source: SourceInput, request_id: str
    ) -> IngestionResult:
        name = " ".join(source.name.split())
        if not name or len(name) > MAX_NAME:
            raise DomainError("invalid", f"A source name needs 1 to {MAX_NAME} characters.")
        prepared = prepare(self.blobs, source.kind, source.data, web=is_web(source.origin))
        payload = {
            "workspace_id": workspace_id,
            "kind": source.kind,
            "name": name,
            "content_hash": prepared.content_hash,
            "origin": source.origin,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            _workspace(conn, ctx, workspace_id)
            now = self.clock.now().isoformat()
            row = conn.execute(
                "SELECT id, current_revision_id FROM sources WHERE owner_id = ?"
                " AND workspace_id = ? AND name = ? AND state != 'deleted'",
                (ctx.owner_id, workspace_id, name),
            ).fetchone()
            if row is not None and current_hash(conn, row["id"]) == prepared.content_hash:
                chunks = conn.execute(
                    "SELECT COUNT(*) FROM source_chunks WHERE revision_id = ?",
                    (row["current_revision_id"],),
                ).fetchone()[0]
                return IngestionResult(
                    row["id"], row["current_revision_id"], False, chunks
                ).to_json()
            if row is None:
                source_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO sources (id, owner_id, workspace_id, kind, name, origin_json,"
                    " state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                    (source_id, ctx.owner_id, workspace_id, stored_kind(source.kind), name,
                     json.dumps({"type": "upload", **source.origin}), now, now),
                )  # fmt: skip
            else:
                source_id = row["id"]
                conn.execute(
                    "UPDATE sources SET kind = ?, origin_json = ? WHERE id = ?",
                    (
                        stored_kind(source.kind),
                        json.dumps({"type": "upload", **source.origin}),
                        source_id,
                    ),
                )
            revision = record_revision(conn, ctx, source_id, prepared, now)
            return IngestionResult(source_id, revision, True, len(prepared.chunks)).to_json()

        with self.db.write() as conn:
            result = apply_once(
                conn, ctx, request_id, "source.ingest", payload, mutation, self.clock
            )
        ingested = IngestionResult(**result)
        if ingested.changed:
            with self.db.read() as conn:
                similar = similar_source(
                    conn, ctx, workspace_id, ingested.source_id, prepared.chunks
                )
            if similar:
                ingested = dataclasses.replace(ingested, similar_to=similar)
        return ingested

    def list_sources(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        """Sources visible in a workspace: its uploads and its linked folders' files."""
        with self.db.read() as conn:
            _workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT s.id, s.kind, s.name, s.folder_id, s.origin_json, s.current_revision_id,"
                " s.updated_at FROM sources s WHERE s.owner_id = ? AND s.state = 'active'"
                f" AND {VISIBLE_IN_WORKSPACE} ORDER BY s.name, s.id",
                (ctx.owner_id, workspace_id, workspace_id),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "kind": r["kind"],
                "name": r["name"],
                "folder_id": r["folder_id"],
                "origin": json.loads(r["origin_json"]),
                "revision": r["current_revision_id"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def delete_source(self, ctx: OwnerContext, source_id: str, request_id: str) -> dict:
        """Remove an upload from search. Its revisions stay for existing citations."""

        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT folder_id FROM sources"
                " WHERE id = ? AND owner_id = ? AND state != 'deleted'",
                (source_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise DomainError("not_found", "That source was not found.")
            if row["folder_id"] is not None:
                raise DomainError(
                    "invalid", "This file comes from a source folder; remove it there instead."
                )
            conn.execute(
                "UPDATE sources SET state = 'deleted', updated_at = ? WHERE id = ?",
                (self.clock.now().isoformat(), source_id),
            )
            from assistant.notebooks.lifecycle import invalidate_source_results_in
            invalidate_source_results_in(conn, ctx, source_id)
            return {"ok": True}

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "source.delete", {"id": source_id}, mutation, self.clock
            )

    # Source folders (owner settings)

    def add_folder(
        self,
        ctx: OwnerContext,
        path: str,
        kind: str,
        request_id: str,
        scan_interval_s: int = DEFAULT_SCAN_INTERVAL_S,
        workspace_ids: list[str] | None = None,
    ) -> dict:
        if kind not in FOLDER_KINDS:
            raise DomainError("invalid", "A folder is either web_notes or plain.")
        if scan_interval_s < 60:
            raise DomainError("invalid", "Scan a folder at most once a minute.")
        resolved = self._checked_path(path, kind)
        payload = {
            "path": str(resolved),
            "kind": kind,
            "scan_interval_s": scan_interval_s,
            "workspace_ids": workspace_ids,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            for workspace_id in workspace_ids or []:
                _workspace(conn, ctx, workspace_id)
            taken = conn.execute(
                "SELECT 1 FROM source_folders"
                " WHERE owner_id = ? AND path = ? AND removed_at IS NULL",
                (ctx.owner_id, str(resolved)),
            ).fetchone()
            if taken:
                raise DomainError("conflict", "That folder is already listed.")
            folder_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO source_folders (id, owner_id, path, kind, scan_interval_s, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (folder_id, ctx.owner_id, str(resolved), kind, scan_interval_s,
                 self.clock.now().isoformat()),
            )  # fmt: skip
            conn.executemany(
                "INSERT INTO source_folder_workspaces (folder_id, workspace_id) VALUES (?, ?)",
                [(folder_id, w) for w in sorted(set(workspace_ids or []))],
            )
            return self._folder_json(conn, _folder_row(conn, ctx, folder_id))

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "source_folder.add", payload, mutation, self.clock
            )

    def list_folders(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM source_folders WHERE owner_id = ? AND removed_at IS NULL"
                " ORDER BY created_at, id",
                (ctx.owner_id,),
            ).fetchall()
            return [self._folder_json(conn, row) for row in rows]

    def list_folder(self, ctx: OwnerContext, folder_id: str) -> dict:
        with self.db.read() as conn:
            return self._folder_json(conn, _folder_row(conn, ctx, folder_id))

    def get_folder(self, ctx: OwnerContext, folder_id: str) -> SourceFolder:
        with self.db.read() as conn:
            row = _folder_row(conn, ctx, folder_id)
        return SourceFolder(row["id"], row["path"], row["kind"], row["scan_interval_s"])

    def remove_folder(self, ctx: OwnerContext, folder_id: str, request_id: str) -> dict:
        """Stop reading a folder. Its sources leave search; nothing in the folder changes."""

        def mutation(conn: sqlite3.Connection) -> dict:
            _folder_row(conn, ctx, folder_id)
            now = self.clock.now().isoformat()
            conn.execute("UPDATE source_folders SET removed_at = ? WHERE id = ?", (now, folder_id))
            conn.execute(
                "UPDATE sources SET state = 'inactive', updated_at = ?"
                " WHERE folder_id = ? AND state = 'active'",
                (now, folder_id),
            )
            return {"ok": True}

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "source_folder.remove", {"id": folder_id}, mutation,
                self.clock,
            )  # fmt: skip

    def request_scan(self, ctx: OwnerContext, folder_id: str, request_id: str) -> Job:
        with self.db.read() as conn:
            _folder_row(conn, ctx, folder_id)
        job = self.jobs.enqueue(ctx, None, SCAN_JOB, {"folder_id": folder_id}, request_id)
        with self.db.write() as conn:
            conn.execute(
                "UPDATE source_folders SET last_scan_job_id = ? WHERE id = ?", (job.id, folder_id)
            )
        return job

    def _checked_path(self, path: str, kind: str) -> Path:
        raw = Path(os.path.expanduser(path))
        if not raw.is_absolute():
            raise DomainError("invalid", "Give the folder's full path.")
        resolved = raw.resolve()
        if not resolved.is_dir():
            raise DomainError("invalid", "That folder does not exist.")
        if resolved == Path(resolved.anchor) or resolved == Path.home().resolve():
            raise DomainError("invalid", "Choose a specific folder, not a whole disk or home.")
        if resolved.is_relative_to(self.data_dir) or self.data_dir.is_relative_to(resolved):
            raise DomainError("invalid", "A source folder cannot hold the assistant's own data.")
        if kind == "web_notes" and not (resolved / "Library" / "catalog.json").is_file():
            raise DomainError("invalid", "A Web Notes folder has Library/catalog.json inside it.")
        return resolved

    def _folder_json(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
        workspaces = [
            r["workspace_id"]
            for r in conn.execute(
                "SELECT workspace_id FROM source_folder_workspaces WHERE folder_id = ?"
                " ORDER BY workspace_id",
                (row["id"],),
            )
        ]
        status = "ok"
        if row["last_scan_job_id"]:
            job = conn.execute(
                "SELECT state FROM jobs WHERE id = ?", (row["last_scan_job_id"],)
            ).fetchone()
            if job and job["state"] in {"queued", "running"}:
                status = "scanning"
        if status == "ok" and not Path(row["path"]).is_dir():
            status = "unavailable"
        return {
            "id": row["id"],
            "path": row["path"],
            "kind": row["kind"],
            "scan_interval_s": row["scan_interval_s"],
            "workspace_ids": workspaces or None,
            "last_scan_at": row["last_scan_at"],
            "status": status,
            "last_report": json.loads(row["last_report_json"]) if row["last_report_json"] else None,
        }


# A source is visible in workspace ? when it is that workspace's upload, or comes from a
# live folder linked to it (a folder linked to no workspace is linked to all of them).
VISIBLE_IN_WORKSPACE = (
    "(s.workspace_id = ? OR (s.folder_id IS NOT NULL AND EXISTS ("
    " SELECT 1 FROM source_folders f WHERE f.id = s.folder_id AND f.removed_at IS NULL"
    " AND (NOT EXISTS (SELECT 1 FROM source_folder_workspaces l WHERE l.folder_id = f.id)"
    " OR EXISTS (SELECT 1 FROM source_folder_workspaces l"
    " WHERE l.folder_id = f.id AND l.workspace_id = ?)))))"
)


def _workspace(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ? AND archived_at IS NULL",
        (workspace_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That workspace was not found.")


def _folder_row(conn: sqlite3.Connection, ctx: OwnerContext, folder_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM source_folders WHERE id = ? AND owner_id = ? AND removed_at IS NULL",
        (folder_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That source folder was not found.")
    return row


def source_ref_available(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    """A stored {kind: source, id, revision?} still names a searchable source."""
    row = conn.execute(
        "SELECT 1 FROM sources WHERE id = ? AND owner_id = ? AND state = 'active'",
        (ref.get("id"), ctx.owner_id),
    ).fetchone()
    if row is None:
        return False
    if ref.get("revision") is None:
        return True
    revision = conn.execute(
        "SELECT 1 FROM source_revisions WHERE id = ? AND source_id = ?",
        (ref["revision"], ref["id"]),
    ).fetchone()
    return revision is not None


# A new source this much inside an existing one (or the reverse) is the same text saved again.
SAME_TEXT = 0.8


def similar_source(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    workspace_id: str,
    source_id: str,
    chunks: list[Chunk],
) -> dict | None:
    """Another visible source with nearly the same text (a page saved twice, a syndicated
    copy, an excerpt of a longer source), so the owner can keep just one."""
    from assistant.retrieval.diversity import containment, shingles

    mine = shingles(" ".join(c.text for c in chunks))
    if len(mine) < 20:
        return None
    rows = conn.execute(
        "SELECT s.id, s.name, group_concat(c.text, ' ') AS text FROM sources s"
        " JOIN source_chunks c ON c.revision_id = s.current_revision_id"
        " WHERE s.owner_id = ? AND s.state = 'active' AND s.id != ? AND "
        + VISIBLE_IN_WORKSPACE
        + " GROUP BY s.id",
        (ctx.owner_id, source_id, workspace_id, workspace_id),
    ).fetchall()
    best = None
    for row in rows:
        theirs = shingles(row["text"] or "")
        overlap = max(containment(mine, theirs), containment(theirs, mine))
        if overlap >= SAME_TEXT and (best is None or overlap > best["overlap"]):
            best = {"source_id": row["id"], "name": row["name"], "overlap": round(overlap, 2)}
    return best
