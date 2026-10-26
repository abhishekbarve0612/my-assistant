"""Nightly backups (scope review item 16): once a day after the backup hour, newest few kept,
the last result shown in Settings and Connections."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.lifecycle import nightly

HEADERS = {"X-Assistant-Request": "1"}
# 22:00 UTC is 03:30 the next morning in Asia/Kolkata, after the default backup hour.
AFTER = datetime(2026, 10, 25, 22, 0, tzinfo=UTC)
BEFORE = datetime(2026, 10, 25, 20, 0, tzinfo=UTC)  # 01:30 local


@pytest.fixture
def app(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path, allowed_hosts=["testserver"])
    return create_app(settings, clock=FrozenClock(AFTER))


def test_due_once_a_day_after_the_hour(app):
    settings = app.state.settings
    assert not nightly.due(settings, BEFORE)
    assert nightly.due(settings, AFTER)
    nightly.run(settings, AFTER)
    assert not nightly.due(settings, AFTER + timedelta(hours=2))
    # The next night, even if the Mac woke a little earlier than the night before.
    assert nightly.due(settings, AFTER + timedelta(hours=23, minutes=40))


def test_run_keeps_the_newest_and_never_touches_other_backups(app, tmp_path):
    settings = app.state.settings.model_copy(update={"backup_keep": 2})
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "backup-manual.zip").write_bytes(b"x")
    for day in range(4):
        info = nightly.run(settings, AFTER + timedelta(days=day))
    assert info["count"] == 2 and info["last_error"] is None
    assert info["last_at"].startswith("2026-10-28T22:00")
    assert (folder / "backup-manual.zip").exists()
    assert not list(folder.glob("*.part"))


def test_a_failure_is_recorded_and_shown_in_connections(app, tmp_path):
    blocked = tmp_path / "not-a-folder"
    blocked.write_text("a file where the folder should be")
    settings = app.state.settings.model_copy(update={"backup_dir": str(blocked)})
    info = nightly.run(settings, AFTER)
    assert info["last_error"] and info["last_at"] is None
    assert nightly.health(settings, AFTER)[0] == "problem"
    # Fixed: the next run clears it.
    nightly.run(app.state.settings, AFTER)
    assert nightly.health(app.state.settings, AFTER)[0] == "ok"
    # Two quiet days later it needs attention again.
    state, summary = nightly.health(app.state.settings, AFTER + timedelta(hours=60))
    assert state == "problem" and "two days" in summary
    with TestClient(app) as client:
        listed = client.get("/api/v1/connections", headers=HEADERS).json()["connections"]
    backup = next(c for c in listed if c["key"] == "backup")
    assert backup["state"] == "ok" and backup["link"] == "/settings#settings-backups"


def test_off_turns_them_off(app):
    settings = app.state.settings.model_copy(update={"backup_dir": "off"})
    assert not nightly.due(settings, AFTER)
    assert nightly.state(settings)["enabled"] is False
    assert nightly.health(settings, AFTER)[0] == "off"


def test_backup_routes(app):
    with TestClient(app) as client:
        first = client.get("/api/v1/maintenance/backups", headers=HEADERS).json()
        assert first["enabled"] and first["count"] == 0 and first["hour"] == 3
        made = client.post("/api/v1/maintenance/backups", headers=HEADERS).json()
        assert made["count"] == 1 and made["last_file"].startswith("nightly-")
