"""Desktop boundaries: actual config parsing, filesystem ownership and process cleanup."""

import contextlib
import io
import json
import os
import socket
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from assistant import desktop
from assistant.core.db import Database
from assistant.core.migrations import LATEST_VERSION


def test_missing_codecs_are_reported_before_loading_speech_models(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(desktop.DesktopError, match="ffmpeg.*ffprobe"):
        desktop.speech({"port": 12555, "token": "test"})


@pytest.mark.skipif(
    sys.platform != "darwin", reason="the short private path is a macOS /private/tmp path"
)
def test_speech_dictionary_uses_a_short_private_path_and_is_cleaned_up(tmp_path):
    source = tmp_path / ("long application folder " * 6) / "espeak-ng-data"
    source.mkdir(parents=True)
    (source / "phontab").write_bytes(b"speech dictionary")
    with desktop.short_speech_data(source) as data:
        assert len(str(data).encode()) < 100
        assert (data / "phontab").read_bytes() == b"speech dictionary"
        assert data.parent.stat().st_mode & 0o777 == 0o700
    assert not data.exists()
    assert (source / "phontab").read_bytes() == b"speech dictionary"


def test_packaged_readiness_is_not_shadowed_by_the_spa(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html>assistant shell</html>")
    settings = desktop.DesktopSettings(_env_file=None, data_dir=tmp_path / "data", web_dist=web)
    app = desktop.create_desktop_app(settings, "this-instance")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/desktop-ready").json() == {"instance": "this-instance"}
        assert "assistant shell" in client.get("/").text


@pytest.mark.fresh_database
def test_incompatible_schema_does_not_change_database(tmp_path, monkeypatch, capsys):
    data_dir = tmp_path / "future-data"
    database = Database(data_dir / "assistant.sqlite3")
    future_version = LATEST_VERSION + 1
    with database.write() as connection:
        connection.execute(
            "CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT)"
        )
        connection.execute("INSERT INTO schema_version VALUES (?, 'future')", (future_version,))
    payload = {
        "settings": {"data_dir": str(data_dir)},
        "resources": str(tmp_path),
        "token": "test-instance",
    }
    monkeypatch.setattr(desktop, "bind_listener", lambda _port: contextlib.nullcontext())
    monkeypatch.setattr(sys, "argv", ["assistant.desktop", "backend"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))

    with pytest.raises(SystemExit) as exit_info:
        desktop.main()

    assert exit_info.value.code == desktop.INCOMPATIBLE_SCHEMA_EXIT_STATUS
    assert f"database has schema steps [{future_version}]" in capsys.readouterr().err
    with database.read() as connection:
        rows = [tuple(row) for row in connection.execute("SELECT * FROM schema_version")]
    assert rows == [(future_version, "future")]


def test_listener_restarts_after_served_connections_and_rejects_active_servers():
    with desktop.bind_listener(0) as server:
        port = server.getsockname()[1]
        client = socket.create_connection(("127.0.0.1", port))
        connection, _ = server.accept()
        connection.close()
        client.close()
        with pytest.raises(desktop.DesktopError):
            desktop.bind_listener(port)
    with desktop.bind_listener(port):
        pass


def test_schema_covers_runtime_options_but_excludes_app_owned_paths():
    schema = {field["id"]: field for field in desktop.schema()}
    assert schema["anthropic_api_key"]["secret"] is True
    assert schema["speech"]["choices"] == ["off", "local"]
    assert schema["provider_mode"]["choices"] == ["demo", "live"]
    assert "web_dist" not in schema and "bind_host" not in schema
    assert "data_dir" in schema and "google_client_secrets_file" in schema


def test_validation_does_not_inherit_shell_keys_or_dotenv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=dotenv-secret\n")
    monkeypatch.setenv("OPENAI_API_KEY", "shell-secret")
    config = desktop.validate({"data_dir": str(tmp_path / "data")})
    assert config["provider_mode"] == "demo"
    assert config["anthropic_api_key"] is None
    assert config["openai_api_key"] is None


@pytest.mark.parametrize(
    "values",
    [
        {"port": 0},
        {"bind_host": "0.0.0.0"},
        {"not_a_setting": "x"},
        {"companion_visual_enabled": True},
        {"speech_url": "file:///etc/passwd"},
        {"data_dir": "relative/data"},
    ],
)
def test_validation_rejects_invalid_or_app_owned_values(values, tmp_path):
    with pytest.raises(desktop.DesktopError):
        desktop.validate({"data_dir": str(tmp_path), **values})


def test_validation_errors_never_return_secret_input(tmp_path):
    with pytest.raises(desktop.DesktopError) as found:
        desktop.validate({"data_dir": str(tmp_path), "anthropic_api_key": {"leak": "private"}})
    assert "private" not in str(found.value)
    assert "anthropic_api_key" in str(found.value)


def test_import_env_resolves_paths_without_changing_source(tmp_path):
    project = tmp_path / "old project"
    project.mkdir()
    source = project / ".env"
    text = (
        'ANTHROPIC_API_KEY="secret-value"\nASSISTANT_DATA_DIR=data\nASSIS'
        "TANT_PORT=8123\nASSISTANT_SPEECH=local\nASSISTANT_GOOGLE_CLIENT_"
        'SECRETS_FILE=client.json\nASSISTANT_POLICY_MODELS={"recall":"ol'
        'lama:qwen3"}\n'
    )
    source.write_text(text)
    config = desktop.import_env(source)
    assert config["anthropic_api_key"] == "secret-value"
    assert config["data_dir"] == str(project / "data")
    assert config["google_client_secrets_file"] == str(project / "client.json")
    assert config["port"] == 8123
    assert config["policy_models"] == {"recall": "ollama:qwen3"}
    assert source.read_text() == text


def test_data_directory_has_one_owner_across_processes(tmp_path):
    with desktop.data_lock(tmp_path):
        code = (
            "from pathlib import Path; from assistant.desktop import data_l"
            "ock; import sys\nwith data_lock(Path(sys.argv[1])): pass"
        )
        result = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True)
        assert result.returncode != 0
        assert b"already in use" in result.stderr
    with desktop.data_lock(tmp_path):
        pass


def test_watch_parent_exits_owned_child_when_parent_goes_away(tmp_path):
    # The guard must also work when a native controller crashes, with no graceful shutdown.
    code = (
        "from assistant.desktop import watch_parent; import time,os\nwat"
        "ch_parent(os.getppid()); print('ready',flush=True); time.sleep"
        "(90)"
    )
    parent = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import subprocess,sys,time; p=subprocess.Popen([sys.executable"
                ",'-c',sys.argv[1]],stdout=open(sys.argv[2],'w')); print(p.pid,"
                "flush=True); time.sleep(90)"
            ),
            code,
            str(tmp_path / "ready"),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    child_pid = int(parent.stdout.readline())
    try:
        end = time.monotonic() + 5
        while not (tmp_path / "ready").exists() and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(0.2)
        parent.terminate()
        parent.wait(timeout=5)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            pytest.fail("child survived controller death")
    finally:
        parent.kill() if parent.poll() is None else None
        try:
            os.kill(child_pid, 9)
        except ProcessLookupError:
            pass


def test_validation_cli_errors_are_structured_without_input(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "assistant.desktop", "validate"],
        input=json.dumps({"data_dir": str(tmp_path), "port": "secret-port"}),
        text=True,
        capture_output=True,
    )
    assert result.returncode == 2
    assert "secret-port" not in result.stdout + result.stderr
    assert "port" in json.loads(result.stdout)["error"]
