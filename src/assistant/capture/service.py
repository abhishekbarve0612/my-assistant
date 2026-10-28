"""Capture from the browser (V4 task K).

A bookmarklet opens the app's capture page and hands it the page's title, URL and text (the
selection, or the page's readable text). The page shows a preview; on confirm it saves that
text as a source, with the URL as provenance. The bookmarklet carries no secret: the capture
page, on the app's own origin, holds a capture token for that device and sends it as a bearer
header, never with cookies. Tokens are stored hashed, can be revoked in Settings, and allow
only listing workspaces and saving a capture.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from html import escape
from urllib.parse import urlsplit

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.sources.html import extract_html
from assistant.sources.models import MAX_DOCUMENT_BYTES, SourceInput
from assistant.sources.service import SourceService

MAX_TOKENS = 10
MAX_TITLE = 300


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _refused() -> DomainError:
    return DomainError("unauthenticated", "This capture link was revoked. Set up capture again.")


class CaptureService:
    def __init__(self, db: Database, clock: Clock, sources: SourceService) -> None:
        self.db = db
        self.clock = clock
        self.sources = sources

    # Tokens, managed from Settings with a signed-in session

    def create_token(self, ctx: OwnerContext, name: str) -> dict:
        name = " ".join(name.split())[:100] or "This device"
        token = secrets.token_urlsafe(32)
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            live = conn.execute(
                "SELECT COUNT(*) FROM capture_tokens WHERE owner_id = ? AND revoked_at IS NULL",
                (ctx.owner_id,),
            ).fetchone()[0]
            if live >= MAX_TOKENS:
                raise DomainError(
                    "conflict", f"Revoke a capture device first (at most {MAX_TOKENS})."
                )
            token_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO capture_tokens (id, owner_id, name, token_hash, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (token_id, ctx.owner_id, name, _hash(token), now),
            )
        # The token itself is shown once, to the capture page that keeps it.
        return {
            "id": token_id,
            "name": name,
            "created_at": now,
            "last_used_at": None,
            "token": token,
        }

    def tokens(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT id, name, created_at, last_used_at FROM capture_tokens"
                " WHERE owner_id = ? AND revoked_at IS NULL ORDER BY created_at",
                (ctx.owner_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def revoke(self, ctx: OwnerContext, token_id: str) -> dict:
        with self.db.write() as conn:
            changed = conn.execute(
                "UPDATE capture_tokens SET revoked_at = ? WHERE id = ? AND owner_id = ?"
                " AND revoked_at IS NULL",
                (stamp(self.clock.now()), token_id, ctx.owner_id),
            ).rowcount
        if not changed:
            raise DomainError("not_found", "That capture device was not found.")
        return {"revoked": token_id}

    # The capture page, with a token

    def authenticate(self, header: str | None) -> OwnerContext:
        scheme, _, token = (header or "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise _refused()
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT id, owner_id FROM capture_tokens WHERE token_hash = ?"
                " AND revoked_at IS NULL",
                (_hash(token.strip()),),
            ).fetchone()
            if row is None:
                raise _refused()
            conn.execute(
                "UPDATE capture_tokens SET last_used_at = ? WHERE id = ?",
                (stamp(self.clock.now()), row["id"]),
            )
        return OwnerContext(owner_id=row["owner_id"], auth_session_id=f"capture:{row['id']}")

    def workspaces(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT id, title FROM workspaces WHERE owner_id = ? ORDER BY title",
                (ctx.owner_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def save(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        *,
        url: str,
        title: str,
        text: str,
        selection: bool,
        request_id: str,
        html: str | None = None,
        meta: dict | None = None,
    ) -> dict:
        """Save exactly the previewed part as a source, with the page as its provenance.

        With `html` (the same part, already cleaned in the browser), the source keeps its
        headings, lists, code and tables; when that HTML has no readable text, the plain text
        is saved instead.
        """
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise DomainError("invalid", "Only web pages (http or https) can be captured.")
        if not text.strip():
            raise DomainError("invalid", "There is no text to save on this page.")
        data = text.encode()
        if len(data) > MAX_DOCUMENT_BYTES:
            raise DomainError("too_large", "That is more than 2 MiB of text. Select a part of it.")
        name = " ".join(title.split())[:MAX_TITLE] or parts.hostname
        origin = {
            "type": "capture",
            "kind": "url",
            "url": url,
            "title": title[:MAX_TITLE],
            "selection": selection,
            "captured_at": stamp(self.clock.now()),
            **_page_meta(meta),
        }
        kind = "text"
        markup = (html or "").strip().encode()
        if markup and len(markup) <= MAX_DOCUMENT_BYTES and _readable(markup):
            # Cleaned in the browser already, so it is read whole, not guessed at again.
            data, kind = _document(title, markup), "html"
            origin["cleaned"] = True
        source = SourceInput(kind=kind, name=name, data=data, origin=origin)
        result = self.sources.ingest(ctx, workspace_id, source, request_id)
        return {
            "source_id": result.source_id,
            "revision": result.revision,
            "changed": result.changed,
            "name": name,
            "url": url,
            "characters": len(text),
            "kind": kind,
            "chunks": result.chunks,
            "similar_to": result.similar_to,
        }


_META = {"author": "author", "published": "date", "site": "sitename"}


def _page_meta(meta: dict | None) -> dict:
    if not isinstance(meta, dict):
        return {}
    return {
        ours: " ".join(value.split())[:300]
        for theirs, ours in _META.items()
        if isinstance(value := meta.get(theirs), str) and value.strip()
    }


def _readable(markup: bytes) -> bool:
    try:
        return any(s.text.strip() for s in extract_html(markup))
    except DomainError:
        return False


def _document(title: str, markup: bytes) -> bytes:
    head = f"<head><title>{escape(' '.join(title.split())[:MAX_TITLE])}</title></head>"
    return b"<html>" + head.encode() + b"<body>" + markup + b"</body></html>"
