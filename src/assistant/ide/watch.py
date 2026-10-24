"""Watched folders: the IDE link for editors without the extension (Zed, IntelliJ, Vim).

He links a folder from the web app by its full path. Every few seconds the worker looks at
the files' sizes and modification times and sends what changed through the same sync path
the extension uses, with the same exclusions. It sees saved files only: no errors list, no
cursor and no stuck signals, so checks are asked for from the app. It never writes there.

Also here: the daily drop of file text for links that ended long enough ago.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from assistant.core.contracts import DomainError, OwnerContext
from assistant.ide import files as F
from assistant.ide.service import IdeService
from assistant.jobs.worker import WorkerContext, register_periodic

WATCH_SECONDS = 4
# What the worker last saw per link: {link_id: {path: (mtime_ns, size)}}. Lost on restart,
# which only means one full comparison by hash (unchanged files still cost nothing).
_SEEN: dict[str, dict[str, tuple[int, int]]] = {}


def checked_root(path: str, data_dir: Path) -> Path:
    raw = Path(os.path.expanduser(str(path)))
    if not raw.is_absolute():
        raise DomainError("invalid", "Give the folder's full path.")
    resolved = raw.resolve()
    if not resolved.is_dir():
        raise DomainError("invalid", "That folder does not exist.")
    if resolved == Path(resolved.anchor) or resolved == Path.home().resolve():
        raise DomainError("invalid", "Choose a project folder, not a whole disk or home.")
    data_dir = data_dir.resolve()
    if resolved.is_relative_to(data_dir) or data_dir.is_relative_to(resolved):
        raise DomainError("invalid", "A watched folder cannot hold the assistant's own data.")
    return resolved


def scan(ide: IdeService, ctx: OwnerContext, link_id: str, root: Path, extra: list[str]) -> dict:
    """Send what changed under `root` since the last look."""
    root = root.resolve()
    seen = _SEEN.setdefault(link_id, {})
    now: dict[str, tuple[int, int]] = {}
    changed: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        rel_dir = here.relative_to(root).as_posix()
        # Don't walk into folders that would be refused anyway (node_modules, .git, build).
        dirnames[:] = [
            d for d in dirnames if not F.excluded(d if rel_dir == "." else f"{rel_dir}/{d}", extra)
        ]
        for name in filenames:
            if len(now) >= F.MAX_FILES:
                break
            full = here / name
            rel = full.relative_to(root).as_posix()
            if F.excluded(rel, extra):
                continue
            try:
                resolved = full.resolve()
                if not resolved.is_relative_to(root) or not resolved.is_file():
                    continue  # a symlink out of the folder is never followed
                stat = resolved.stat()
            except OSError:
                continue
            if stat.st_size > F.MAX_FILE_BYTES:
                continue
            mark = (stat.st_mtime_ns, stat.st_size)
            now[rel] = mark
            if seen.get(rel) == mark:
                continue
            try:
                data = resolved.read_bytes()
            except OSError:
                continue
            if F.is_text(data):
                changed.append({"path": rel, "text": data.decode("utf-8")})
    removed = [path for path in seen if path not in now]
    _SEEN[link_id] = now
    if not changed and not removed:
        return {"stored": [], "skipped": []}
    return ide.sync(ctx, link_id, files=changed, removed=removed)


def _watch_all(ctx: WorkerContext) -> None:
    ide = IdeService(ctx.db, ctx.clock)
    with ctx.db.read() as conn:
        rows = conn.execute(
            "SELECT l.id, l.owner_id, l.root_path, l.excludes_json,"
            " COALESCE(s.excludes_json, '[]') AS owner_excludes FROM ide_links l"
            " LEFT JOIN ide_settings s ON s.owner_id = l.owner_id"
            " WHERE l.mode = 'watch' AND l.state = 'linked'"
        ).fetchall()
    for row in rows:
        root = Path(row["root_path"] or "")
        if not root.is_dir():
            continue
        owner = OwnerContext(owner_id=row["owner_id"], auth_session_id="ide:watch")
        extra = json.loads(row["owner_excludes"]) + json.loads(row["excludes_json"])
        scan(ide, owner, row["id"], root, extra)


def _forget_old(ctx: WorkerContext) -> None:
    IdeService(ctx.db, ctx.clock).forget_old()


register_periodic("ide.watch_folders", WATCH_SECONDS, _watch_all)
register_periodic("ide.forget_old_files", 6 * 60 * 60, _forget_old)
