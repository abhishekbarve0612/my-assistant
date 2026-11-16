"""Notebook documents must preserve writing and reject active/ambiguous content."""

from copy import deepcopy

import pytest

from assistant.core.contracts import DomainError
from assistant.notebooks.document import canonical_bytes, document_text, validate_document
from assistant.notebooks.render import render_document

P = "00000000000000000000000000000001"


def document(text="A😀é B", kind="paragraph"):
    return {
        "schema_version": 1,
        "title": "Study",
        "content": {
            "type": "doc",
            "content": [
                {
                    "type": kind,
                    "attrs": {"block_id": P},
                    "content": [{"type": "text", "text": text}],
                }
            ],
        },
        "annotations": [],
        "sources": [],
        "origins": [],
    }


def test_literal_code_whitespace_and_unicode_survive_projection():
    doc = document("if ready:\n    print('😀')\n", "codeBlock")
    assert document_text(validate_document(doc)) == "if ready:\n    print('😀')\n"
    assert "    print(&#x27;😀&#x27;)" in render_document(doc)
    assert b"\\ud83d" not in canonical_bytes(doc)


def test_validation_does_not_mutate_owner_document():
    doc = document()
    before = deepcopy(doc)
    validate_document(doc)
    assert doc == before


@pytest.mark.parametrize(
    "change", ["duplicate", "script", "attribute", "version", "surrogate", "remote_image"]
)
def test_unsafe_or_ambiguous_document_is_rejected(change):
    doc = document()
    node = doc["content"]["content"][0]
    if change == "duplicate":
        doc["content"]["content"].append(deepcopy(node))
    if change == "script":
        node["type"] = "script"
    if change == "attribute":
        node["attrs"]["onclick"] = "alert(1)"
    if change == "version":
        doc["schema_version"] = 99
    if change == "surrogate":
        node["content"][0]["text"] = "\ud800"
    if change == "remote_image":
        doc["content"]["content"] = [
            {
                "type": "image",
                "attrs": {"block_id": P, "src": "https://example.org/tracker.png", "alt": ""},
            }
        ]
    with pytest.raises(DomainError):
        validate_document(doc)


@pytest.mark.parametrize(
    "change", ["nested_doc", "text_in_table", "code_marks", "annotation", "source", "origin"]
)
def test_schema_and_metadata_are_validated(change):
    doc = document()
    if change == "nested_doc":
        doc["content"]["content"] = [{"type": "doc", "content": []}]
    if change == "text_in_table":
        doc["content"]["content"][0]["type"] = "table"
    if change == "code_marks":
        doc["content"]["content"][0]["type"] = "codeBlock"
        doc["content"]["content"][0]["content"][0]["marks"] = [{"type": "bold"}]
    if change == "annotation":
        doc["annotations"] = [{"body": 123}]
    if change == "source":
        doc["sources"] = [{"url": "javascript:alert(1)"}]
    if change == "origin":
        doc["origins"] = [{"type": "invented"}]
    with pytest.raises(DomainError):
        validate_document(doc)


def test_export_projection_keeps_source_labels_and_assistant_origins():
    doc = document()
    doc["sources"] = [{"label": "Course chapter", "url": "https://example.org/chapter"}]
    doc["origins"] = [
        {"kind": "assistant", "block_ids": [P], "assistance_id": "assist", "patch_id": "p1"}
    ]
    out = render_document(doc)
    assert "Course chapter" in out
    assert "Assistant addition" in out


@pytest.mark.parametrize("bad", [None, [], {}, 42])
def test_malformed_node_type_has_domain_error(bad):
    doc = document()
    doc["content"]["content"][0]["type"] = bad
    with pytest.raises(DomainError):
        validate_document(doc)


def test_shared_unicode_fixture_has_exact_canonical_bytes():
    import json
    from pathlib import Path

    payload = Path("tests/fixtures/notebooks/unicode.json").read_bytes().rstrip(b"\n")
    assert canonical_bytes(validate_document(json.loads(payload))) == payload
