"""Read a Web Notes library in place: catalog order, titles, and canonical pages only.

A Web Notes source root holds `Library/catalog.json` (version 1: a folder tree under
`root` plus a `trash` list) and canonical pages at `Library/<page.source>`, where the
source is `content/<folder slugs>/<page slug>.html`. History (`Library/.history`), trash
(`Library/.trash` and the catalog's trash entries), and generated copies (the web app's
`public/library` bundle) are not canonical; they are skipped and reported.

The reader never writes. Paths come only from the catalog, must match the canonical
pattern, and must resolve inside the library after symlinks.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

_SOURCE = re.compile(r"^content/(?:[a-z0-9-]+/)*[a-z0-9-]+\.html$")
_PAGE_ID = re.compile(r"^pg_[a-f0-9-]{36}$")


@dataclass
class WebNotesListing:
    entries: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)


class WebNotesError(Exception):
    """The catalog is missing or unreadable; nothing in the folder can be trusted."""


class WebNotesReader:
    def entries(self, root: Path) -> list[dict]:
        return self.read(root).entries

    def read(self, root: Path) -> WebNotesListing:
        root = Path(root).resolve()
        library = root / "Library"
        catalog_file = library / "catalog.json"
        try:
            catalog = json.loads(catalog_file.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WebNotesError(f"Library/catalog.json could not be read: {exc}") from exc
        if not isinstance(catalog, dict) or catalog.get("version") != 1:
            raise WebNotesError("Library/catalog.json is not a version 1 catalog.")
        root_node = catalog.get("root")
        if not isinstance(root_node, dict) or root_node.get("kind") != "folder":
            raise WebNotesError("Library/catalog.json has no root folder.")

        listing = WebNotesListing()
        canonical: set[str] = set()

        def visit(node: dict, trail: list[dict]) -> None:
            for order, child in enumerate(node.get("children") or []):
                if not isinstance(child, dict):
                    continue
                if child.get("kind") == "folder":
                    folder = {k: child.get(k) for k in ("id", "title", "slug")}
                    visit(child, [*trail, folder])
                elif child.get("kind") == "page":
                    entry = self._page(library, child, trail, order, listing)
                    if entry is not None:
                        canonical.add(entry["path"])
                        listing.entries.append(entry)

        visit(root_node, [])
        for item in catalog.get("trash") or []:
            node = item.get("node") if isinstance(item, dict) else None
            if isinstance(node, dict):
                listing.skipped.append(
                    {"path": item.get("storage", ""), "id": node.get("id"), "reason": "trash"}
                )
        self._report_extra_files(root, library, canonical, listing)
        return listing

    @staticmethod
    def _page(
        library: Path, node: dict, trail: list[dict], order: int, listing: WebNotesListing
    ) -> dict | None:
        page_id = node.get("id")
        source = node.get("source") or _derived_source(node, trail)
        if not isinstance(page_id, str) or not _PAGE_ID.match(page_id):
            listing.skipped.append({"path": source or "", "reason": "invalid_id"})
            return None
        if not isinstance(source, str) or not _SOURCE.match(source):
            listing.skipped.append({"path": str(source), "id": page_id, "reason": "unsafe_path"})
            return None
        target = library / source
        resolved = target.resolve()
        if not resolved.is_relative_to(library):
            listing.skipped.append({"path": source, "id": page_id, "reason": "outside_folder"})
            return None
        if not resolved.is_file():
            listing.skipped.append({"path": source, "id": page_id, "reason": "missing"})
            return None
        return {
            "id": page_id,
            "title": str(node.get("title") or page_id),
            "path": source,
            "file": resolved,
            "hierarchy": [t["title"] for t in trail],
            "folder_ids": [t["id"] for t in trail],
            "order": order,
        }

    @staticmethod
    def _report_extra_files(
        root: Path, library: Path, canonical: set[str], listing: WebNotesListing
    ) -> None:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            here = Path(dirpath)
            relative = here.relative_to(root).as_posix()
            if relative.split("/")[0] in {".git", "node_modules"}:
                dirnames[:] = []
                continue
            dirnames.sort()
            for name in sorted(filenames):
                if not name.endswith(".html"):
                    continue
                path = here / name
                rel_library = (
                    path.relative_to(library).as_posix() if path.is_relative_to(library) else None
                )
                if rel_library in canonical:
                    continue
                rel_root = path.relative_to(root).as_posix()
                if rel_library is not None and rel_library.startswith(".history/"):
                    reason = "history"
                elif rel_library is not None and rel_library.startswith(".trash/"):
                    reason = "trash"
                elif "/public/library/" in f"/{rel_root}":
                    reason = "generated_copy"
                else:
                    reason = "not_in_catalog"
                listing.skipped.append({"path": rel_root, "reason": reason})


def _derived_source(node: dict, trail: list[dict]) -> str | None:
    # Catalogs without `source` (such as the web app's generated copy) imply it from slugs.
    slugs = [t.get("slug") for t in trail] + [node.get("slug")]
    if not all(isinstance(s, str) and s for s in slugs):
        return None
    return "/".join(["content", *slugs[:-1], f"{slugs[-1]}.html"])
