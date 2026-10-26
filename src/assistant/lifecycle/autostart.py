"""Start with the Mac (scope review item 17): macOS launch agents that run the assistant, and
optionally the local speech server, at login, and start them again if they crash.

`python -m assistant autostart install [--speech]` writes the agents to ~/Library/LaunchAgents
and starts them; `stop` and `start` pause them (stop before a restore); `remove` takes them
away; `status` says what launchd knows. Logs go to `<data_dir>/logs/`.

An agent runs this same Python from this folder, so it reads the same .env. A clean exit (a
stop) stays stopped; a crash is restarted after ten seconds.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from assistant.config import Settings

APP = "com.my-assistant.app"
SPEECH = "com.my-assistant.speech"
# What launchd gives a login item: Homebrew's folders too, so ollama and docker are found.
PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

Runner = Callable[[list[str]], subprocess.CompletedProcess]


@dataclass
class Agent:
    label: str
    arguments: list[str]
    folder: Path
    log: Path

    def plist(self) -> dict:
        return {
            "Label": self.label,
            "ProgramArguments": self.arguments,
            "WorkingDirectory": str(self.folder),
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "ThrottleInterval": 10,
            "ProcessType": "Interactive",
            "EnvironmentVariables": {"PATH": PATH, "PYTHONUNBUFFERED": "1"},
            "StandardOutPath": str(self.log),
            "StandardErrorPath": str(self.log),
        }


def agents(settings: Settings, folder: Path, *, speech: bool) -> list[Agent]:
    logs = settings.data_dir.resolve() / "logs"
    found = [Agent(APP, [sys.executable, "-m", "assistant", "run"], folder, logs / "assistant.log")]
    if speech:
        server = shutil.which("mlx_audio.server")
        if server is None:
            raise AutostartError(
                "mlx_audio.server isn't on PATH. Install it first (setup step 10), or leave out"
                " --speech."
            )
        arguments = [server, "--host", "127.0.0.1", "--port", "8880"]
        found.append(Agent(SPEECH, arguments, folder, logs / "speech.log"))
    return found


class AutostartError(Exception):
    pass


class Autostart:
    def __init__(
        self,
        settings: Settings,
        folder: Path | None = None,
        home: Path | None = None,
        run: Runner | None = None,
        uid: int | None = None,
    ) -> None:
        self.settings = settings
        self.folder = (folder or Path.cwd()).resolve()
        self.home = home or Path.home()
        self.run = run or _run
        self.uid = uid if uid is not None else os.getuid()

    def path(self, label: str) -> Path:
        return self.home / "Library" / "LaunchAgents" / f"{label}.plist"

    def installed(self) -> list[str]:
        return [label for label in (APP, SPEECH) if self.path(label).exists()]

    def install(self, *, speech: bool) -> list[Path]:
        if not (self.folder / "pyproject.toml").exists():
            raise AutostartError(
                f"Run this from the assistant's folder (no pyproject.toml in {self.folder})."
            )
        written = []
        for agent in agents(self.settings, self.folder, speech=speech):
            agent.log.parent.mkdir(parents=True, exist_ok=True)
            path = self.path(agent.label)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._unload(agent.label)  # a reinstall replaces the old one
            path.write_bytes(plistlib.dumps(agent.plist()))
            self._load(agent.label)
            written.append(path)
        if not speech and self.path(SPEECH).exists():
            self._unload(SPEECH)
            self.path(SPEECH).unlink()
        return written

    def start(self) -> list[str]:
        labels = self.installed()
        if not labels:
            raise AutostartError("Not installed. Run `python -m assistant autostart install`.")
        for label in labels:
            self._load(label)
        return labels

    def stop(self) -> list[str]:
        labels = self.installed()
        for label in labels:
            self._unload(label)
        return labels

    def remove(self) -> list[str]:
        labels = self.stop()
        for label in labels:
            self.path(label).unlink(missing_ok=True)
        return labels

    def status(self) -> dict[str, str]:
        """For each installed agent: running (with its pid), stopped, or not loaded."""
        found = {}
        for label in self.installed():
            result = self.run(["launchctl", "print", f"gui/{self.uid}/{label}"])
            if result.returncode != 0:
                found[label] = "not loaded (run `autostart start`)"
                continue
            lines = {
                key.strip(): value.strip()
                for key, _, value in (
                    line.partition(" = ") for line in result.stdout.splitlines() if " = " in line
                )
            }
            if lines.get("state") == "running":
                found[label] = f"running (pid {lines.get('pid', '?')})"
            else:
                last = lines.get("last exit code")
                found[label] = "stopped" + (f", last exit {last}" if last else "")
        return found

    def _load(self, label: str) -> None:
        result = self.run(["launchctl", "bootstrap", f"gui/{self.uid}", str(self.path(label))])
        # 37 / "already loaded" (5 on some versions) means it is in already: kick it instead.
        if result.returncode != 0:
            self.run(["launchctl", "kickstart", f"gui/{self.uid}/{label}"])

    def _unload(self, label: str) -> None:
        self.run(["launchctl", "bootout", f"gui/{self.uid}/{label}"])


def _run(command: list[str]) -> subprocess.CompletedProcess:
    if sys.platform != "darwin":
        raise AutostartError("Start-at-login uses macOS launch agents; this isn't a Mac.")
    return subprocess.run(command, capture_output=True, text=True, check=False)
