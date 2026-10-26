"""Start with the Mac (scope review item 17): launch agents written, loaded, stopped, removed."""

import plistlib
import subprocess

import pytest

from assistant.config import Settings
from assistant.lifecycle import autostart
from assistant.lifecycle.autostart import APP, SPEECH, Autostart, AutostartError


@pytest.fixture
def setup(tmp_path):
    folder = tmp_path / "my-assistant"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("")
    calls: list[list[str]] = []
    states = {}

    def run(command):
        calls.append(command)
        if command[1] == "print":
            label = command[2].rsplit("/", 1)[1]
            if label not in states:
                return subprocess.CompletedProcess(command, 113, "", "not found")
            return subprocess.CompletedProcess(command, 0, states[label], "")
        return subprocess.CompletedProcess(command, 0, "", "")

    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    auto = Autostart(settings, folder=folder, home=tmp_path / "home", run=run, uid=501)
    return auto, calls, states


def test_install_writes_a_restarting_login_agent_and_starts_it(setup):
    auto, calls, _ = setup
    [path] = auto.install(speech=False)
    plist = plistlib.loads(path.read_bytes())
    assert path.name == f"{APP}.plist" and path.parent.name == "LaunchAgents"
    assert plist["ProgramArguments"][1:] == ["-m", "assistant", "run"]
    assert plist["WorkingDirectory"] == str(auto.folder)
    assert plist["RunAtLoad"] is True and plist["KeepAlive"] == {"SuccessfulExit": False}
    assert plist["StandardOutPath"].endswith("logs/assistant.log")
    assert ["launchctl", "bootstrap", "gui/501", str(path)] in calls
    assert (auto.settings.data_dir / "logs").is_dir()


def test_speech_agent_needs_the_server_installed(setup, monkeypatch):
    auto, _, _ = setup
    monkeypatch.setattr(autostart.shutil, "which", lambda name: None)
    with pytest.raises(AutostartError, match="mlx_audio.server"):
        auto.install(speech=True)
    monkeypatch.setattr(autostart.shutil, "which", lambda name: "/Users/me/.local/bin/" + name)
    paths = auto.install(speech=True)
    speech = plistlib.loads(paths[1].read_bytes())
    assert speech["Label"] == SPEECH and speech["ProgramArguments"][-1] == "8880"
    # Reinstalling without --speech takes the speech agent away.
    auto.install(speech=False)
    assert auto.installed() == [APP]


def test_status_stop_start_and_remove(setup):
    auto, calls, states = setup
    auto.install(speech=False)
    states[APP] = "\tstate = running\n\tpid = 4242\n"
    assert auto.status() == {APP: "running (pid 4242)"}
    states[APP] = "\tstate = not running\n\tlast exit code = 1\n"
    assert auto.status() == {APP: "stopped, last exit 1"}
    del states[APP]
    assert "not loaded" in auto.status()[APP]
    assert auto.stop() == [APP] and calls[-1] == ["launchctl", "bootout", f"gui/501/{APP}"]
    auto.start()
    assert calls[-1][:2] == ["launchctl", "bootstrap"]
    assert auto.remove() == [APP] and auto.installed() == []
    with pytest.raises(AutostartError, match="Not installed"):
        auto.start()


def test_install_refuses_outside_the_assistant_folder(setup, tmp_path):
    auto, _, _ = setup
    auto.folder = tmp_path
    with pytest.raises(AutostartError, match="pyproject.toml"):
        auto.install(speech=False)
