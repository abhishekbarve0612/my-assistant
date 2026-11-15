"""Pure, bounded validation of the editable notebook representation."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from copy import deepcopy

from assistant.core.contracts import DomainError

type NotebookDocument = dict
MAX_BYTES = 2 * 1024 * 1024
NODE_ATTRS = {
    "doc": set(),
    "text": set(),
    "paragraph": {"block_id"},
    "heading": {"block_id", "level"},
    "codeBlock": {"block_id", "language"},
    "bulletList": {"block_id"},
    "orderedList": {"block_id", "start"},
    "listItem": {"block_id"},
    "blockquote": {"block_id"},
    "hardBreak": {"block_id"},
    "horizontalRule": {"block_id"},
    "table": {"block_id"},
    "tableRow": {"block_id"},
    "tableCell": {"block_id", "colspan", "rowspan"},
    "tableHeader": {"block_id", "colspan", "rowspan"},
    "details": {"block_id", "open"},
    "detailsSummary": {"block_id"},
    "detailsContent": {"block_id"},
    "image": {"block_id", "src", "alt"},
    **{
        k: {"block_id", "title"}
        for k in ("definition", "example", "comparison", "formula", "commonMistake", "question")
    },
}
MARK_ATTRS = {
    "bold": set(),
    "italic": set(),
    "underline": set(),
    "strike": set(),
    "code": set(),
    "textStyle": {"color"},
    "highlight": {"color"},
    "link": {"href"},
}
COLORS = {"default", "red", "amber", "green", "blue", "purple"}
HIGHLIGHTS = {"none", "yellow", "green", "blue", "pink"}
ID = re.compile(r"^[0-9a-f]{32}$")


def invalid(message="This notebook document is not valid."):
    raise DomainError("invalid", message)


def canonical_bytes(document) -> bytes:
    try:
        return json.dumps(
            document, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (ValueError, TypeError, UnicodeError, RecursionError):
        invalid()


def document_hash(document) -> str:
    return hashlib.sha256(canonical_bytes(document)).hexdigest()


def validate_document(value: dict) -> NotebookDocument:
    if not isinstance(value, dict) or set(value) != {
        "schema_version",
        "title",
        "content",
        "annotations",
        "sources",
        "origins",
    }:
        invalid()
    if value["schema_version"] != 1 or type(value["schema_version"]) is not int:
        invalid("This document version is read-only in this app.")
    if not isinstance(value["title"], str) or len(value["title"]) > 200:
        invalid("A title must be 200 characters or fewer.")
    if len(canonical_bytes(value)) > MAX_BYTES:
        raise DomainError("too_large", "A notebook document must be 2 MiB or smaller.")
    seen = set()
    count = 0

    def visit(node, depth=0):
        nonlocal count
        count += 1
        if depth > 32 or count > 10000 or not isinstance(node, dict):
            invalid("This document has too much nesting or too many blocks.")
        kind = node.get("type")
        if (
            not isinstance(kind, str)
            or kind not in NODE_ATTRS
            or set(node) - {"type", "attrs", "content", "text", "marks"}
        ):
            invalid()
        attrs = node.get("attrs", {})
        if not isinstance(attrs, dict) or set(attrs) - NODE_ATTRS[kind]:
            invalid()
        if kind not in {"doc", "text"}:
            bid = attrs.get("block_id")
            if not isinstance(bid, str) or not ID.fullmatch(bid) or bid in seen:
                invalid("Every block needs a unique identity.")
            seen.add(bid)
        if kind == "text":
            if not isinstance(node.get("text"), str) or "content" in node:
                invalid()
        elif "text" in node:
            invalid()
        if kind == "heading" and attrs.get("level") not in (1, 2, 3):
            invalid()
        if kind == "image":
            src = attrs.get("src", "")
            if not isinstance(src, str) or not re.fullmatch(
                r"data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+", src
            ):
                invalid("Paste an inline PNG, JPEG or WebP image.")
            try:
                data = base64.b64decode(src.split(",", 1)[1], validate=True)
            except ValueError:
                invalid()
            if not (
                data.startswith(b"\x89PNG\r\n\x1a\n")
                or data.startswith(b"\xff\xd8\xff")
                or (data.startswith(b"RIFF") and data[8:12] == b"WEBP")
            ):
                invalid("The image content does not match a supported image.")
            if not isinstance(attrs.get("alt", ""), str):
                invalid()
        children = node.get("content", [])
        if not isinstance(children, list):
            invalid()
        for child in children:
            visit(child, depth + 1)
        marks = node.get("marks", [])
        if not isinstance(marks, list):
            invalid()
        for mark in marks:
            if not isinstance(mark, dict) or set(mark) - {"type", "attrs"}:
                invalid()
            name, ma = mark.get("type"), mark.get("attrs", {})
            if (
                not isinstance(name, str)
                or name not in MARK_ATTRS
                or not isinstance(ma, dict)
                or set(ma) - MARK_ATTRS[name]
            ):
                invalid()
            if name == "textStyle" and ma.get("color") not in COLORS:
                invalid()
            if name == "highlight" and ma.get("color") not in HIGHLIGHTS:
                invalid()
            if name == "link":
                href = ma.get("href")
                if not isinstance(href, str) or not re.match(r"^(https?://|#)", href):
                    invalid()
        for key, val in attrs.items():
            if key in {"colspan", "rowspan", "start", "level"}:
                if isinstance(val, bool) or not isinstance(val, int) or not 1 <= val <= 10000:
                    invalid()
            elif key == "open":
                if not isinstance(val, bool):
                    invalid()
            elif not isinstance(val, str):
                invalid()

    if not isinstance(value["content"], dict) or value["content"].get("type") != "doc":
        invalid()
    visit(value["content"])
    blocks = set(NODE_ATTRS) - {
        "doc",
        "text",
        "hardBreak",
        "listItem",
        "tableRow",
        "tableCell",
        "tableHeader",
        "detailsSummary",
        "detailsContent",
    }
    inline = {"text", "hardBreak"}

    def shape(node):
        kind = node["type"]
        children = node.get("content", [])
        allowed = (
            {"text"}
            if kind == "codeBlock"
            else inline
            if kind in {"paragraph", "heading", "detailsSummary"}
            else blocks
        )
        allowed = (
            {"tableRow"}
            if kind == "table"
            else {"tableCell", "tableHeader"}
            if kind == "tableRow"
            else {"listItem"}
            if kind in {"bulletList", "orderedList"}
            else allowed
        )
        if kind in {"image", "horizontalRule", "hardBreak", "text"}:
            allowed = set()
        if kind == "details":
            if [c["type"] for c in children] != ["detailsSummary", "detailsContent"]:
                invalid()
            allowed = {"detailsSummary", "detailsContent"}
        for child in children:
            if child["type"] not in allowed:
                invalid()
            if kind == "codeBlock" and child.get("marks"):
                invalid()
            shape(child)

    shape(value["content"])
    for field in ("annotations", "sources", "origins"):
        if not isinstance(value[field], list) or any(not isinstance(x, dict) for x in value[field]):
            invalid()
    metadata_ids = set()
    for a in value["annotations"]:
        if set(a) - {"id", "label", "body", "anchor", "quote", "origin"}:
            invalid()
        if not isinstance(a.get("id"), str) or not ID.fullmatch(a["id"]) or a["id"] in metadata_ids:
            invalid()
        metadata_ids.add(a["id"])
        if a.get("label") not in {"My example", "Why?", "Still unclear", "Remember"}:
            invalid()
        if not isinstance(a.get("body"), str) or len(a["body"]) > 10000:
            invalid()
        if not isinstance(a.get("quote", ""), str):
            invalid()
        anchor = a.get("anchor")
        if anchor is not None:
            if not isinstance(anchor, dict) or set(anchor) - {"block_id", "start", "end", "quote"}:
                invalid()
            if anchor.get("block_id") not in seen:
                invalid()
            if not isinstance(anchor.get("quote", ""), str):
                invalid()
            for key in ("start", "end"):
                if key in anchor and (type(anchor[key]) is not int or anchor[key] < 0):
                    invalid()
    for source in value["sources"]:
        if set(source) - {
            "id",
            "label",
            "url",
            "page",
            "timestamp",
            "source_id",
            "revision",
            "location_id",
        }:
            invalid()
        if not isinstance(source.get("label"), str):
            invalid()
        if any(not isinstance(v, str) for v in source.values()):
            invalid()
        if source.get("url") and not re.match(r"^https?://", source["url"]):
            invalid()
        if source.get("source_id") and not source.get("revision"):
            invalid()
    for origin in value["origins"]:
        if set(origin) - {
            "id",
            "kind",
            "block_ids",
            "assistance_id",
            "patch_id",
            "source_id",
            "revision",
            "owner_edited",
        }:
            invalid()
        if origin.get("kind") not in {"owner", "source", "assistant"}:
            invalid()
        if not isinstance(origin.get("block_ids"), list) or any(
            x not in seen for x in origin["block_ids"]
        ):
            invalid()
        if origin["kind"] == "assistant" and (
            not origin.get("assistance_id") or not origin.get("patch_id")
        ):
            invalid()
    from assistant.notebooks.render import render_document

    if len(render_document(value).encode()) > MAX_BYTES:
        raise DomainError("too_large", "The rendered notebook must be 2 MiB or smaller.")
    return deepcopy(value)


def document_text(document) -> str:
    def text(node):
        if node["type"] == "text":
            return node["text"]
        if node["type"] == "hardBreak":
            return "\n"
        parts = [text(c) for c in node.get("content", [])]
        return ("\n" if node["type"] == "doc" else "").join(parts)

    out = text(document["content"])
    annotations = [str(a.get("body", "")) for a in document["annotations"]]
    return "\n".join([out, *annotations])
