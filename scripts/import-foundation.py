"""Copy the allowlisted foundation from Chatty into this project and record what was copied.

Only the files named in ALLOWLIST are read. Nothing in the source checkout is modified.
Run from the project root:

    python scripts/import-foundation.py --chatty /path/to/chatty

The manifest (docs/architecture/source-manifest.json) records the source baseline, every
copied file with its SHA-256, and the exclusion rules, so a later import can be compared.
"""

import argparse
import hashlib
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

CHATTY_BASELINE = "d1bc5078d2f48ddd24c6a3a3304cec5f8f448456"

# (path in Chatty, path in this project). Python files are limited to modules with no
# dependency on Chatty's companion code (personas, store, memory, dreams, events).
ALLOWLIST: tuple[tuple[str, str], ...] = (
    ("src/chatty/pricing.py", "src/chatty/pricing.py"),
    ("src/chatty/providers/__init__.py", "src/chatty/providers/__init__.py"),
    ("src/chatty/providers/base.py", "src/chatty/providers/base.py"),
    ("src/chatty/providers/anthropic_provider.py", "src/chatty/providers/anthropic_provider.py"),
    ("src/chatty/providers/openai_compat.py", "src/chatty/providers/openai_compat.py"),
    ("src/chatty/providers/catalog.py", "src/chatty/providers/catalog.py"),
    ("tests/test_pricing.py", "tests/chatty/test_pricing.py"),
    ("tests/test_anthropic_provider.py", "tests/chatty/test_anthropic_provider.py"),
    ("uv.lock", "uv.lock"),
    ("web/package.json", "web/package.json"),
    ("web/package-lock.json", "web/package-lock.json"),
    ("web/tsconfig.json", "web/tsconfig.json"),
    ("web/vite.config.ts", "web/vite.config.ts"),
    ("web/src/ui/Button.tsx", "web/src/ui/Button.tsx"),
    ("web/src/ui/Icon.tsx", "web/src/ui/Icon.tsx"),
    ("web/src/spending/format.ts", "web/src/spending/format.ts"),
    ("web/src/spending/format.test.ts", "web/src/spending/format.test.ts"),
)

# Never copied, whatever the allowlist says: repository metadata, secrets, runtime data,
# dependency trees, build output, personal content, and worktrees.
EXCLUDED_PARTS = (
    ".git",
    ".env",
    "data",
    "node_modules",
    "dist",
    ".next",
    ".content",
    "Library",
    "content",
    "worktrees",
    ".worktrees",
)


def is_excluded(relative: str) -> bool:
    parts = Path(relative).parts
    return any(part in EXCLUDED_PARTS or part.startswith(".env") for part in parts)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(chatty: Path, project: Path) -> dict:
    files = []
    for source_rel, target_rel in ALLOWLIST:
        if is_excluded(source_rel) or is_excluded(target_rel):
            raise SystemExit(f"refusing excluded path: {source_rel}")
        source = chatty / source_rel
        if not source.is_file():
            raise SystemExit(f"missing source file: {source}")
        target = project / target_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        files.append({"source": source_rel, "target": target_rel, "sha256": sha256(source)})
    manifest = {
        "source": "chatty",
        "baseline_commit": CHATTY_BASELINE,
        "source_path": str(chatty),
        "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "excluded_parts": list(EXCLUDED_PARTS),
        "files": files,
        "notes": (
            "Chatty and this project have the same owner; Chatty has no separate licence "
            "file. The source checkout was read only; nothing was written to it."
        ),
    }
    out = project / "docs/architecture/source-manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chatty", type=Path, required=True)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    manifest = run(args.chatty.resolve(), args.project.resolve())
    print(f"copied {len(manifest['files'])} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
