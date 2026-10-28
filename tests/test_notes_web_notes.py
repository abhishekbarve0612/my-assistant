"""Notes written into the owner's Web Notes library as drafts, the way its editor writes."""

import json
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

from assistant.core.contracts import DomainError
from assistant.notes import web_notes
from assistant.sources.web_notes import WebNotesReader

PAGE = "<!doctype html><html><head><title>T</title></head><body><p>{}</p></body></html>"
EDITOR = Path(__file__).resolve().parents[2] / "web-notes" / "src/lib/library/catalog.mjs"


def library(root: Path) -> Path:
    page_id = f"pg_{uuid.uuid4()}"
    catalog = {
        "version": 1,
        "root": {"id": "root", "kind": "folder", "title": "Library", "slug": "", "children": [
            {"id": f"fo_{uuid.uuid4()}", "kind": "folder", "title": "Java", "slug": "java",
             "children": [{"id": page_id, "kind": "page", "title": "Streams", "slug": "streams",
                           "source": "content/java/streams.html"}]},
        ]},
        "trash": [],
    }  # fmt: skip
    (root / "Library/content/java").mkdir(parents=True)
    (root / "Library/content/java/streams.html").write_text(PAGE.format("streams"))
    (root / "Library/catalog.json").write_text(json.dumps(catalog, indent=2) + "\n")
    return root


def catalog(root: Path) -> dict:
    return json.loads((root / "Library/catalog.json").read_text())


def test_a_draft_lands_in_the_from_assistant_folder(tmp_path):
    root = library(tmp_path)
    first = web_notes.write_draft(root, "Consistent hashing", PAGE.format("one"))
    again = web_notes.write_draft(root, "Consistent hashing", PAGE.format("two"))
    assert first["created"] and again["created"] and first["page_id"] != again["page_id"]
    (folder,) = [c for c in catalog(root)["root"]["children"] if c["slug"] == "from-assistant"]
    assert folder["title"] == "From assistant"
    assert [c["slug"] for c in folder["children"]] == ["consistent-hashing", "consistent-hashing-2"]
    assert first["path"] == "Library/content/from-assistant/consistent-hashing.html"
    entries = WebNotesReader().read(root).entries
    assert {e["title"] for e in entries} == {"Streams", "Consistent hashing"}
    assert not list(root.glob(".library-*"))  # stage and backup are gone


def test_updating_a_draft_keeps_the_old_page_in_history_even_after_a_move(tmp_path):
    root = library(tmp_path)
    made = web_notes.write_draft(root, "Raft", PAGE.format("first"))
    # The owner moved it into Java in the editor.
    data = catalog(root)
    folder = next(c for c in data["root"]["children"] if c["slug"] == "from-assistant")
    node = folder["children"].pop()
    java = data["root"]["children"][0]
    node["source"] = "content/java/raft.html"
    java["children"].append(node)
    shutil.move(
        root / "Library/content/from-assistant/raft.html",
        root / "Library" / node["source"],
    )
    (root / "Library/catalog.json").write_text(json.dumps(data, indent=2) + "\n")
    updated = web_notes.write_draft(root, "Raft", PAGE.format("second"), made["page_id"])
    assert not updated["created"] and updated["path"] == "Library/content/java/raft.html"
    assert "second" in (root / "Library/content/java/raft.html").read_text()
    (old,) = (root / "Library/.history").iterdir()
    assert old.name.startswith(made["page_id"]) and "first" in old.read_text()


def test_only_whole_documents_within_the_limit_are_written(tmp_path):
    root = library(tmp_path)
    with pytest.raises(DomainError):
        web_notes.write_draft(root, "x", "<p>fragment</p>")
    with pytest.raises(DomainError):
        web_notes.write_draft(root, "x", PAGE.format("a" * (1024 * 1024)))


@pytest.mark.skipif(not EDITOR.exists() or not shutil.which("node"), reason="no web-notes")
def test_the_editor_accepts_the_catalog_it_finds(tmp_path):
    root = library(tmp_path)
    web_notes.write_draft(root, "Café notes", PAGE.format("x"))
    script = (
        f"import {{ validateCatalog }} from '{EDITOR.as_uri()}';"
        "import fs from 'node:fs';"
        "const c = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));"
        "const r = validateCatalog(c); if (!r.ok) { console.error(r.errors); process.exit(1); }"
    )
    done = subprocess.run(
        ["node", "--input-type=module", "-e", script, str(root / "Library/catalog.json")],
        capture_output=True, text=True,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
