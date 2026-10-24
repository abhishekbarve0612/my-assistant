"""Which files of a linked folder the assistant may hold, and small helpers over their text.

The editor extension filters before sending, and the app filters again on arrival, so a
bug or an older extension can't put a key file or a build folder into the database. Paths
are always relative to the linked folder, with forward slashes; anything absolute, with a
`..` part, or matching a never-sent pattern is refused. Only text is kept, at most
MAX_FILE_BYTES per file.
"""

from __future__ import annotations

import fnmatch
import zlib
from pathlib import PurePosixPath

from assistant.agent.policies import squash
from assistant.core.contracts import DomainError

MAX_FILE_BYTES = 200_000
MAX_FILES = 500
MAX_PATH = 400
MAX_EXCLUDES = 40
# Never sent, whatever the owner's own patterns say. Matched against the path and each part.
NEVER = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.keystore",
    "*.jks",
    "id_rsa*",
    "id_ed25519*",
    "*.sqlite3",
    "*.db",
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "build",
    "dist",
    "out",
    "target",
    ".gradle",
    ".idea",
    ".vscode",
    ".DS_Store",
    "*.class",
    "*.jar",
    "*.pyc",
    "*.o",
    "*.so",
    "*.dylib",
    "*.exe",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.pdf",
    "*.zip",
    "*.lock",
    "package-lock.json",
    "credentials*",
    "secrets*",
)


def clean_path(path: str) -> str:
    """A safe relative path, or a DomainError."""
    if not isinstance(path, str) or not path.strip() or len(path) > MAX_PATH:
        raise DomainError("invalid", "A file path needs 1 to 400 characters.")
    path = path.strip().replace("\\", "/")
    pure = PurePosixPath(path)
    if pure.is_absolute() or path.startswith("~") or ":" in pure.parts[0]:
        raise DomainError("invalid", "File paths must be relative to the linked folder.")
    parts = [p for p in pure.parts if p not in ("", ".")]
    if not parts or ".." in parts:
        raise DomainError("invalid", "File paths must stay inside the linked folder.")
    return "/".join(parts)


def clean_excludes(patterns: list[str] | None) -> list[str]:
    patterns = [p.strip() for p in (patterns or []) if isinstance(p, str) and p.strip()]
    if len(patterns) > MAX_EXCLUDES or any(len(p) > 200 for p in patterns):
        raise DomainError("invalid", f"At most {MAX_EXCLUDES} exclusions, 200 characters each.")
    return list(dict.fromkeys(patterns))


def excluded(path: str, extra: list[str] = ()) -> bool:
    """True when `path` (already clean) must never be stored."""
    parts = path.split("/")
    for pattern in (*NEVER, *extra):
        pattern = pattern.rstrip("/")
        if fnmatch.fnmatch(path, pattern) or any(fnmatch.fnmatch(p, pattern) for p in parts):
            return True
    return False


def is_text(data: bytes) -> bool:
    if b"\x00" in data[:8_000]:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def pack(text: str) -> bytes:
    return zlib.compress(text.encode("utf-8"), 6)


def unpack(blob: bytes) -> str:
    return zlib.decompress(blob).decode("utf-8")


def numbered(text: str, start: int = 1, end: int | None = None) -> str:
    """Lines `start` to `end` (1-based, inclusive) with their numbers, as the model sees them."""
    lines = text.splitlines()
    end = len(lines) if end is None else min(end, len(lines))
    start = max(1, start)
    width = len(str(end or 1))
    return "\n".join(f"{n:>{width}} | {lines[n - 1]}" for n in range(start, end + 1))


def around(text: str, line: int | None, budget: int = 4_000) -> tuple[str, int, int]:
    """The part of a file around `line` that fits `budget` characters, with its line range."""
    lines = text.splitlines() or [""]
    if len(text) <= budget:
        return numbered(text), 1, len(lines)
    centre = min(max(line or 1, 1), len(lines))
    start = end = centre
    size = len(lines[centre - 1])
    while True:
        grew = False
        if start > 1 and size + len(lines[start - 2]) < budget:
            start -= 1
            size += len(lines[start - 1]) + 8
            grew = True
        if end < len(lines) and size + len(lines[end]) < budget:
            end += 1
            size += len(lines[end - 1]) + 8
            grew = True
        if not grew:
            break
    return numbered(text, start, end), start, end


def locate(text: str, quote: str) -> tuple[int, int] | None:
    """The 1-based line range a reviewer's quote came from, compared letters and digits only
    (the same way quotes are checked), or None when it isn't in the file."""
    target = squash(quote)
    if not target:
        return None
    joined, owner = [], []  # each squashed character, and the line it came from
    for number, line in enumerate(text.splitlines(), 1):
        part = squash(line)
        joined.append(part)
        owner.extend([number] * len(part))
    at = "".join(joined).find(target)
    if at < 0:
        return None
    return owner[at], owner[at + len(target) - 1]


def symbol_range(text: str, name: str) -> tuple[int, int] | None:
    """Lines of a class, interface, record, enum or function named `name`, found by braces or
    indentation. Good enough for practice-sized files; the extension sends exact ranges when
    the editor knows them."""
    import re

    lines = text.splitlines()
    header = re.compile(
        rf"^\s*(?:[\w@<>\[\],]+\s+)*(?:class|interface|record|enum|def|fun|func|function)\s+"
        rf"{re.escape(name)}\b|^\s*(?:[\w<>\[\],]+\s+)+{re.escape(name)}\s*\("
    )
    for i, line in enumerate(lines):
        if not header.search(line):
            continue
        if line.rstrip().endswith(":"):  # Python: until the indentation returns
            indent = len(line) - len(line.lstrip())
            end = i
            for j in range(i + 1, len(lines)):
                if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                    break
                end = j
            return i + 1, end + 1
        depth, opened = 0, False
        for j in range(i, len(lines)):
            depth += lines[j].count("{") - lines[j].count("}")
            opened = opened or "{" in lines[j]
            if opened and depth <= 0:
                return i + 1, j + 1
        return i + 1, len(lines)
    return None
