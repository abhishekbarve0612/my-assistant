"""A small Web Notes library on disk, shaped like the real one (catalog version 1)."""

import json
from pathlib import Path

DSA = "fo_00000000-0000-4000-8000-000000000001"
SEARCH = "fo_00000000-0000-4000-8000-000000000002"
BINARY = "pg_00000000-0000-4000-8000-000000000011"
TWO_POINTERS = "pg_00000000-0000-4000-8000-000000000012"
HEAPS = "pg_00000000-0000-4000-8000-000000000013"
TRASHED = "pg_00000000-0000-4000-8000-000000000014"


def page(title: str, body: str) -> str:
    return (
        f"<!doctype html><html><head><title>{title}</title></head>"
        f"<body><h1>{title}</h1><p>{body}</p></body></html>"
    )


def build(root: Path) -> Path:
    library = root / "Library"
    catalog = {
        "version": 1,
        "root": {
            "id": "root",
            "kind": "folder",
            "title": "Library",
            "slug": "",
            "children": [
                {
                    "id": DSA,
                    "kind": "folder",
                    "title": "DSA",
                    "slug": "dsa",
                    "children": [
                        {
                            "id": SEARCH,
                            "kind": "folder",
                            "title": "Searching",
                            "slug": "searching",
                            "children": [
                                {
                                    "id": TWO_POINTERS,
                                    "kind": "page",
                                    "title": "Two Pointers",
                                    "slug": "two-pointers",
                                    "source": "content/dsa/searching/two-pointers.html",
                                },
                                {
                                    "id": BINARY,
                                    "kind": "page",
                                    "title": "Binary Search",
                                    "slug": "binary-search",
                                    "source": "content/dsa/searching/binary-search.html",
                                },
                            ],
                        },
                        {
                            "id": HEAPS,
                            "kind": "page",
                            "title": "Heaps",
                            "slug": "heaps",
                            "source": "content/dsa/heaps.html",
                        },
                    ],
                }
            ],
        },
        "trash": [
            {
                "node": {"id": TRASHED, "kind": "page", "title": "Old", "slug": "old"},
                "originalParent": DSA,
                "originalIndex": 0,
                "storage": f".trash/{TRASHED}",
            }
        ],
    }
    files = {
        "content/dsa/searching/two-pointers.html": page("Two Pointers", "Walk from both ends."),
        "content/dsa/searching/binary-search.html": page("Binary Search", "Halve the range."),
        "content/dsa/heaps.html": page("Heaps", "Smallest on top, ConcurrentHashMap aside."),
        f".trash/{TRASHED}": page("Old", "Trashed page."),
        f".history/{BINARY}-1700000000000-x.html": page("Binary Search", "An older version."),
        "content/dsa/stray.html": page("Stray", "Not in the catalog."),
    }
    library.mkdir(parents=True)
    (library / "catalog.json").write_text(json.dumps(catalog, indent=2))
    for rel, text in files.items():
        path = library / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    generated = root / "web" / "public" / "library" / "pages" / f"{BINARY}.html"
    generated.parent.mkdir(parents=True)
    generated.write_text(page("Binary Search", "Generated copy."))
    return root


def snapshot(root: Path) -> dict:
    """Every file's bytes and mtime, to prove a scan wrote nothing."""
    return {
        str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }
