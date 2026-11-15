"""Explicit, non-destructive conversion of a legacy note into a notebook copy."""

import uuid

from bs4 import BeautifulSoup

from assistant.library.preview import markdown_to_html, sanitize
from assistant.notebooks.document import validate_document


def preview_conversion(library, ctx, note_id, revision):
    note = library.get_note(ctx, note_id, revision)
    source = note["content"] if note["format"] == "html" else markdown_to_html(note["content"])
    soup = BeautifulSoup(sanitize(source), "html.parser")
    nodes = []
    warnings = []
    for tag in soup.find_all(["p", "h1", "h2", "h3", "pre", "li", "blockquote"]):
        if tag.find_parent(["pre", "li", "blockquote"]):
            continue
        kind = (
            "codeBlock"
            if tag.name == "pre"
            else "heading"
            if tag.name.startswith("h")
            else "paragraph"
        )
        attrs = {
            "block_id": uuid.uuid5(
                uuid.NAMESPACE_URL, f"notebook-conversion:{note_id}:{revision}:{len(nodes)}"
            ).hex
        }
        if kind == "heading":
            attrs["level"] = int(tag.name[1])
        nodes.append(
            {"type": kind, "attrs": attrs, "content": [{"type": "text", "text": tag.get_text()}]}
            if tag.get_text()
            else {"type": kind, "attrs": attrs}
        )
    if soup.find(["table", "img", "details", "svg"]):
        warnings.append(
            "Tables, images and advanced layout need review in this text-first "
            "conversion. The original is preserved."
        )
    if not nodes:
        nodes = [
            {
                "type": "paragraph",
                "attrs": {
                    "block_id": uuid.uuid5(
                        uuid.NAMESPACE_URL, f"notebook-conversion:{note_id}:{revision}:{len(nodes)}"
                    ).hex
                },
                "content": [
                    {"type": "text", "text": soup.get_text(" ", strip=True) or "Converted note"}
                ],
            }
        ]
    document = validate_document(
        {
            "schema_version": 1,
            "title": note["title"] + " (copy)"
            if len(note["title"]) < 190
            else note["title"][:190] + " (copy)",
            "content": {"type": "doc", "content": nodes},
            "annotations": [],
            "sources": [],
            "origins": [],
        }
    )
    return {
        "document": document,
        "warnings": warnings,
        "original_ref": {"note_id": note_id, "revision": revision},
        "workspace_id": note["workspace_id"],
    }
