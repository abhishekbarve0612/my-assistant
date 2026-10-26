"""Nightly backups (scope review item 16): the operator backup, made by the worker once a
day at or after ASSISTANT_BACKUP_HOUR local time, keeping the newest ASSISTANT_BACKUP_KEEP.

A Mac asleep at that hour backs up when it next runs. The last result is kept in
`<data_dir>/backup-state.json` for Settings and Connections; a backup is whole-database, so
it isn't owner data.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from assistant.config import Settings
from assistant.core.clock import stamp
from assistant.lifecycle.backup import create_backup

log = logging.getLogger(__name__)

LABEL = "nightly"
# A day's backup counts once this much has passed, so it doesn't drift later each day.
MIN_GAP = timedelta(hours=20)
# Older than this, Connections shows the backup as needing attention.
STALE = timedelta(hours=50)


def backup_folder(settings: Settings) -> Path | None:
    if settings.backup_dir and settings.backup_dir.strip().lower() == "off":
        return None
    if settings.backup_dir:
        return Path(settings.backup_dir).expanduser()
    return settings.data_dir / "backups"


def state(settings: Settings) -> dict:
    folder = backup_folder(settings)
    saved = _read_state(settings)
    found = sorted(folder.glob(f"{LABEL}-*.zip")) if folder and folder.is_dir() else []
    last = found[-1] if found else None
    return {
        "enabled": folder is not None,
        "folder": str(folder) if folder else None,
        "hour": settings.backup_hour,
        "keep": settings.backup_keep,
        "count": len(found),
        "last_at": saved.get("last_at"),
        "last_file": last.name if last else None,
        "last_size": last.stat().st_size if last else None,
        "last_error": saved.get("last_error"),
        "last_error_at": saved.get("last_error_at"),
    }


def due(settings: Settings, now: datetime) -> bool:
    if backup_folder(settings) is None:
        return False
    local = now.astimezone(ZoneInfo(settings.timezone))
    if local.hour < settings.backup_hour:
        return False
    last = _read_state(settings).get("last_attempt_at")
    return last is None or now - datetime.fromisoformat(last) >= MIN_GAP


def run(settings: Settings, now: datetime) -> dict:
    """Make a backup now and prune old ones. Failures are recorded, not raised."""
    folder = backup_folder(settings)
    saved = _read_state(settings)
    saved["last_attempt_at"] = stamp(now)
    try:
        if folder is None:
            raise RuntimeError("Backups are turned off (ASSISTANT_BACKUP_DIR=off).")
        folder.mkdir(parents=True, exist_ok=True)
        path = create_backup(settings, label=LABEL, target_dir=folder)
        removed = prune(folder, settings.backup_keep)
        saved.update(last_at=stamp(now), last_error=None, last_error_at=None)
        log.info("nightly backup written: %s (removed %d old)", path, len(removed))
    except Exception as exc:  # noqa: BLE001 - the error is shown in Settings
        error = str(exc)[:300] or exc.__class__.__name__
        saved.update(last_error=error, last_error_at=stamp(now))
        log.warning("nightly backup failed: %s", exc)
    _write_state(settings, saved)
    return state(settings)


def health(settings: Settings, now: datetime) -> tuple[str, str]:
    """(state, summary) for Connections: off, untested (none yet), ok, or problem."""
    info = state(settings)
    if not info["enabled"]:
        return "off", "Nightly backups are turned off."
    last_at, error_at = info["last_at"], info["last_error_at"]
    if error_at and (not last_at or error_at > last_at):
        return "problem", f"The last backup failed: {info['last_error']}"
    if last_at is None:
        return "untested", f"The first backup is made after {settings.backup_hour}:00."
    if now - datetime.fromisoformat(last_at) > STALE:
        return "problem", "No backup in over two days. Is the worker running?"
    return "ok", f"{info['count']} kept in {info['folder']}."


def prune(folder: Path, keep: int) -> list[Path]:
    """Delete all but the newest `keep` nightly backups. Other backups are never touched."""
    found = sorted(folder.glob(f"{LABEL}-*.zip"))
    old = found[: max(0, len(found) - keep)]
    for path in old:
        path.unlink(missing_ok=True)
    return old


def _state_path(settings: Settings) -> Path:
    return settings.data_dir / "backup-state.json"


def _read_state(settings: Settings) -> dict:
    try:
        return json.loads(_state_path(settings).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _write_state(settings: Settings, data: dict) -> None:
    path = _state_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=1), "utf-8")
    temp.replace(path)
