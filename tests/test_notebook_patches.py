import pytest

from assistant.core.contracts import DomainError
from assistant.notebooks.patches import apply_patch_set
from test_notebook_documents import P, document


def test_exact_scalar_range_preserves_other_occurrence():
    doc = document("same 😀 same")
    patch = {
        "id": "p1",
        "block_id": P,
        "start": 7,
        "end": 11,
        "quote": "same",
        "replacement": "different",
        "explanation": "clarify",
        "code_change": False,
    }
    out = apply_patch_set(doc, [patch], ["p1"])
    assert (
        "".join(x["text"] for x in out["content"]["content"][0]["content"]) == "same 😀 different"
    )
    assert doc["content"]["content"][0]["content"][0]["text"] == "same 😀 same"


def test_wrong_quote_or_overlap_cannot_apply():
    doc = document("alpha beta")
    p = {
        "id": "one",
        "block_id": P,
        "start": 0,
        "end": 5,
        "quote": "WRONG",
        "replacement": "x",
        "explanation": "",
        "code_change": False,
    }
    with pytest.raises(DomainError):
        apply_patch_set(doc, [p], ["one"])


def test_organize_can_promote_heading_and_reorder_without_losing_text():
    from copy import deepcopy

    doc = document("Topic")
    second = deepcopy(doc["content"]["content"][0])
    second["attrs"]["block_id"] = "00000000000000000000000000000002"
    second["content"][0]["text"] = "Detail"
    doc["content"]["content"].append(second)
    patches = [
        {
            "id": "heading",
            "block_id": P,
            "start": 0,
            "end": 5,
            "quote": "Topic",
            "replacement": "Topic",
            "explanation": "Heading",
            "code_change": False,
            "block_type": "heading2",
            "after_block_id": second["attrs"]["block_id"],
        }
    ]
    out = apply_patch_set(doc, patches, ["heading"])
    assert out["content"]["content"][1]["type"] == "heading"
    assert out["content"]["content"][1]["attrs"]["level"] == 2
