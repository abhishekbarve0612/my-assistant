"""Writing a note into the owner's Web Notes library as a draft, the way its editor writes.

The page goes into a "From assistant" folder at the top of `Library/catalog.json`, so the
owner reviews it there and moves it where it belongs. The write follows the Web Notes editor
(web-notes src/lib/library/files.mjs): the whole Library is copied to a stage folder, changed
there, checked, and swapped in only if the catalog did not change meanwhile; replacing a page
keeps the old HTML in `Library/.history/<page id>-<ms>-<uuid>.html`. Nothing is published:
the owner runs `npm run library` when the page is ready.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import unicodedata
import uuid
from pathlib import Path

from assistant.core.contracts import DomainError

FOLDER_TITLE = "From assistant"
FOLDER_SLUG = "from-assistant"
MAX_PAGE_BYTES = 1024 * 1024  # the editor's limit
_SOURCE = re.compile(r"^content/(?:[a-z0-9-]+/)*[a-z0-9-]+\.html$")


def slug_for(title: str) -> str:
    """As the editor's slugFor: accents dropped, lower case, runs of other characters to -."""
    text = unicodedata.normalize("NFKD", title)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def _revision(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _catalog_bytes(catalog: dict) -> bytes:
    # JSON.stringify(catalog, null, 2) plus a newline, so the editor sees its own format.
    return (json.dumps(catalog, indent=2, ensure_ascii=False) + "\n").encode()


def _no_symlinks(path: Path) -> None:
    for item in [path, *path.rglob("*")]:
        if item.is_symlink():
            raise DomainError("invalid", f"The Web Notes library has a symlink: {item.name}")


def _find(node: dict, page_id: str) -> dict | None:
    if node.get("id") == page_id:
        return node
    for child in node.get("children") or []:
        found = _find(child, page_id)
        if found is not None:
            return found
    return None


def _folder(catalog: dict) -> dict:
    root = catalog["root"]
    for child in root["children"]:
        if child.get("kind") == "folder" and child.get("slug") == FOLDER_SLUG:
            return child
    for child in root["children"]:
        if child.get("slug", "").lower() == FOLDER_SLUG:
            raise DomainError("invalid", "A page named from-assistant is in the way.")
    folder = {
        "id": f"fo_{uuid.uuid4()}",
        "kind": "folder",
        "title": FOLDER_TITLE,
        "slug": FOLDER_SLUG,
        "children": [],
    }
    root["children"].append(folder)
    return folder


def write_draft(root: Path, title: str, page: str, page_id: str | None = None) -> dict:
    """Create (or, with `page_id` still in the folder, replace) a draft page. Returns the
    page's id, its source path, and whether it was created."""
    library = Path(root) / "Library"
    if not page.lstrip().lower().startswith("<!doctype html"):
        raise DomainError("invalid", "A Web Notes page is a complete HTML document.")
    data = page.encode()
    if len(data) > MAX_PAGE_BYTES:
        raise DomainError("too_large", "This note is over the Web Notes 1 MiB page limit.")
    try:
        before = (library / "catalog.json").read_bytes()
        catalog = json.loads(before.decode())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DomainError("not_found", "The Web Notes library could not be read.") from exc
    if catalog.get("version") != 1 or not isinstance(catalog.get("trash"), list):
        raise DomainError("invalid", "The Web Notes catalog is not a version 1 catalog.")
    _no_symlinks(library)
    stage = Path(root) / f".library-stage-{uuid.uuid4()}"
    backup = Path(root) / f".library-backup-{uuid.uuid4()}"
    shutil.copytree(library, stage, symlinks=True)
    try:
        folder = _folder(catalog)
        # The owner may have moved the draft out of the folder; it is still the same page.
        node = _find(catalog["root"], page_id) if page_id else None
        created = node is None
        if created:
            base = slug_for(title) or "note"
            taken = {c.get("slug", "").lower() for c in folder["children"]}
            slug, n = base, 2
            while slug in taken:
                slug, n = f"{base}-{n}", n + 1
            node = {"id": f"pg_{uuid.uuid4()}", "kind": "page", "title": title.strip() or slug,
                    "slug": slug, "source": f"content/{FOLDER_SLUG}/{slug}.html"}  # fmt: skip
            folder["children"].append(node)
        if not _SOURCE.match(node["source"]):
            raise DomainError("invalid", "Unsafe Web Notes content path.")
        target = stage / node["source"]
        if not created and target.exists():
            history = stage / ".history"
            history.mkdir(exist_ok=True)
            stamp = int(time.time() * 1000)
            shutil.copyfile(target, history / f"{node['id']}-{stamp}-{uuid.uuid4()}.html")
            node["title"] = title.strip() or node["title"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        (stage / "catalog.json").write_bytes(_catalog_bytes(catalog))
        # A second read closes the gap between staging and the swap, as the editor does.
        if _revision((library / "catalog.json").read_bytes()) != _revision(before):
            raise DomainError("stale_revision", "Web Notes changed meanwhile; try again.")
        library.rename(backup)
        try:
            stage.rename(library)
        except OSError:
            backup.rename(library)
            raise
        shutil.rmtree(backup, ignore_errors=True)
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
    return {"page_id": node["id"], "path": f"Library/{node['source']}", "created": created}
