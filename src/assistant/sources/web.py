"""The readable part of a web page, and what the page says about itself.

A page saved from the web carries menus, sidebars, "related posts", cookie banners, comment
threads and footers around the text worth reading. Trafilatura (the strongest open extractor
on the 2026 WCXB benchmark) finds the main content and keeps its headings, lists, code and
tables, as HTML our heading-aware reader then sections. When it finds too little, the whole
page is read as before, so a page is never lost to a bad guess.

Only pages from the web are read this way. The owner's own files and folders (Web Notes
pages among them) are read whole: their side panels are content, not clutter.
"""

from __future__ import annotations

import html
import logging

log = logging.getLogger(__name__)

# Less readable text than this from the main-content pass means it guessed wrong.
MIN_MAIN_CHARS = 250
_META_FIELDS = ("title", "author", "date", "sitename", "url", "description")


def _decoded(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def main_content(data: bytes) -> bytes | None:
    """The page's main content as HTML (with its <title>), or None to read the whole page."""
    try:
        import trafilatura
    except ImportError:  # pragma: no cover - a declared dependency
        return None
    page = _decoded(data)
    try:
        body = trafilatura.extract(
            page,
            output_format="html",
            include_formatting=True,
            include_tables=True,
            include_comments=False,
            include_links=False,
            include_images=False,
        )
        meta = trafilatura.extract_metadata(page)
    except Exception:  # noqa: BLE001 - a third-party parser; fall back to the whole page
        log.warning("main-content extraction failed; reading the whole page", exc_info=True)
        return None
    if not body:
        return None
    text = trafilatura.extract(page, include_comments=False, include_tables=True) or ""
    if len(text.strip()) < MIN_MAIN_CHARS:
        return None
    title = (meta.title if meta else None) or ""
    head = f"<head><title>{html.escape(title)}</title></head>" if title else ""
    return body.replace("<html>", f"<html>{head}", 1).encode()


def page_metadata(data: bytes) -> dict:
    """Title, author, date, site name, canonical URL and description, where the page says."""
    try:
        import trafilatura

        meta = trafilatura.extract_metadata(_decoded(data))
    except Exception:  # noqa: BLE001
        return {}
    if meta is None:
        return {}
    found = {}
    for field in _META_FIELDS:
        value = getattr(meta, field, None)
        if isinstance(value, str) and value.strip():
            found["canonical_url" if field == "url" else field] = " ".join(value.split())[:500]
    return found
