import json

import pytest

import web_notes_tree as tree
from assistant.sources.web_notes import WebNotesError, WebNotesReader


def test_reader_returns_only_active_canonical_pages(tmp_path):
    root = tree.build(tmp_path / "notes")
    listing = WebNotesReader().read(root)
    assert [(e["title"], e["hierarchy"], e["order"]) for e in listing.entries] == [
        ("Two Pointers", ["DSA", "Searching"], 0),
        ("Binary Search", ["DSA", "Searching"], 1),
        ("Heaps", ["DSA"], 1),
    ]
    binary = listing.entries[1]
    assert binary["id"] == tree.BINARY
    assert binary["path"] == "content/dsa/searching/binary-search.html"
    assert binary["folder_ids"] == [tree.DSA, tree.SEARCH]
    reasons = sorted((s["reason"], s["path"]) for s in listing.skipped)
    assert reasons == [
        ("generated_copy", f"web/public/library/pages/{tree.BINARY}.html"),
        ("history", f"Library/.history/{tree.BINARY}-1700000000000-x.html"),
        ("not_in_catalog", "Library/content/dsa/stray.html"),
        ("trash", f".trash/{tree.TRASHED}"),
    ]


def test_reader_writes_nothing(tmp_path):
    root = tree.build(tmp_path / "notes")
    before = tree.snapshot(root)
    WebNotesReader().read(root)
    assert tree.snapshot(root) == before


def test_unsafe_and_escaping_paths_are_skipped(tmp_path):
    root = tree.build(tmp_path / "notes")
    outside = tmp_path / "secret.html"
    outside.write_text(tree.page("Secret", "Outside the folder."))
    heaps = root / "Library" / "content" / "dsa" / "heaps.html"
    heaps.unlink()
    heaps.symlink_to(outside)
    catalog_file = root / "Library" / "catalog.json"
    catalog = json.loads(catalog_file.read_text())
    two = catalog["root"]["children"][0]["children"][0]["children"][0]
    two["source"] = "../../secret.html"
    catalog_file.write_text(json.dumps(catalog))
    listing = WebNotesReader().read(root)
    assert [e["title"] for e in listing.entries] == ["Binary Search"]
    reasons = {s.get("id"): s["reason"] for s in listing.skipped if s.get("id")}
    assert reasons[tree.HEAPS] == "outside_folder"
    assert reasons[tree.TWO_POINTERS] == "unsafe_path"


def test_missing_or_bad_catalog(tmp_path):
    with pytest.raises(WebNotesError):
        WebNotesReader().read(tmp_path)
    (tmp_path / "Library").mkdir()
    (tmp_path / "Library" / "catalog.json").write_text("{not json")
    with pytest.raises(WebNotesError):
        WebNotesReader().read(tmp_path)


def test_catalog_without_source_paths_derives_them(tmp_path):
    root = tree.build(tmp_path / "notes")
    catalog_file = root / "Library" / "catalog.json"
    catalog = json.loads(catalog_file.read_text())
    del catalog["root"]["children"][0]["children"][1]["source"]
    catalog_file.write_text(json.dumps(catalog))
    titles = [e["title"] for e in WebNotesReader().entries(root)]
    assert "Heaps" in titles
