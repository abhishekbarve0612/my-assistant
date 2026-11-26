"""Private desktop launcher contract. Credentials arrive on stdin, never command lines.

This module deliberately adds no HTTP configuration API or privileged web bridge.
The native controller owns preferences, Keychain, and service lifecycle.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import get_args
from urllib.parse import urlsplit

from dotenv import dotenv_values
from pydantic import SecretStr, ValidationError

from assistant.config import Settings
from assistant.core.db import UnsupportedSchemaError

OWNED = {"bind_host", "web_dist"}
ROOT = Path.home() / "Library/Application Support/Personal Assistant"
PATH_FIELDS = {"data_dir", "practice_dir", "practice_catalog", "google_client_secrets_file"}
INCOMPATIBLE_SCHEMA_EXIT_STATUS = 78


class DesktopError(ValueError):
    """A user-correctable error whose text never contains credential input."""


class DesktopSettings(Settings):
    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, **_):
        return (init_settings,)


def _default_settings() -> DesktopSettings:
    return DesktopSettings(_env_file=None, data_dir=ROOT / "data", port=8000, bind_host="127.0.0.1")


def _group(name: str) -> str:
    if any(part in name for part in ("speech", "tts_", "stt_")):
        return "Local voice"
    if any(part in name for part in ("model", "api_key", "ollama", "oxyy", "gateway", "provider")):
        return "Models and keys"
    if any(part in name for part in ("data_dir", "backup", "practice_dir", "practice_catalog")):
        return "Storage and backups"
    if any(part in name for part in ("google", "telegram", "phone", "push", "searxng")):
        return "Connections"
    return "Advanced"


LABELS = {
    "provider_mode": "Reply mode",
    "speech": "Speech service",
    "speech_url": "Speech server address",
    "gateway_url": "Custom gateway address",
    "gateway_api_key": "Custom gateway API key",
    "oxyy_url": "Oxyy address",
    "oxyy_api_key": "Oxyy API key",
    "tts_model": "Read-aloud model",
    "stt_model": "Transcription model",
    "tts_voice": "Default voice",
    "data_dir": "Assistant data folder",
    "primary_model": "Conversation model",
    "background_model": "Background model",
    "light_model": "Light-task model",
    "owner_passphrase": "Phone sign-in passphrase",
    "port": "Assistant port",
    "google_client_secrets_file": "Google OAuth client file",
}
HELP = {
    "provider_mode": (
        "Demo makes no model calls. Live uses your models and existing spending limits; "
        "background work can resume."
    ),
    "data_dir": (
        "Choose a new folder or existing assistant data. "
        "Stop the previous installation before using its folder."
    ),
    "speech": (
        "Local enables Kokoro and Whisper. Voice controls such as speed are in Assistant settings."
    ),
    "speech_url": (
        "Use http://127.0.0.1:8880/v1 for bundled voice. "
        "Turn off Manage local voice to use an external server."
    ),
    "models": (
        "Optional model catalog overrides as a JSON array. "
        "Existing model choices and budgets are in Assistant settings."
    ),
    "policy_models": "Optional JSON object mapping policy names to model IDs.",
    "backup_dir": (
        "An absolute folder path, blank for the default, or off to disable nightly backups."
    ),
}


def schema() -> list[dict]:
    defaults = _default_settings().model_dump(mode="json")
    result = []
    for name, field in DesktopSettings.model_fields.items():
        if name in OWNED:
            continue
        args = get_args(field.annotation)
        secret = field.annotation is SecretStr or SecretStr in args
        literal_args = get_args(field.annotation)
        choices = (
            list(literal_args)
            if literal_args and all(isinstance(item, str) for item in literal_args)
            else []
        )
        value = defaults[name]
        kind = "boolean" if isinstance(value, bool) else "text"
        if isinstance(value, (dict, list)):
            kind = "json"
        result.append(
            {
                "id": name,
                "label": LABELS.get(name, name.replace("_", " ").capitalize()),
                "group": _group(name),
                "secret": secret,
                "kind": kind,
                "choices": choices,
                "default": None if secret else value,
                "help": HELP.get(name, ""),
            }
        )
    return result


def validate(values: dict) -> dict:
    if not isinstance(values, dict):
        raise DesktopError("Settings must be an object.")
    known = {field["id"]: field for field in schema()}
    unknown = set(values) - set(known)
    if unknown:
        raise DesktopError("Unsupported settings: " + ", ".join(sorted(unknown)))
    parsed = dict(values)
    defaults = _default_settings().model_dump(mode="json")
    for name, value in list(parsed.items()):
        if isinstance(value, str) and not value.strip():
            parsed[name] = defaults[name]
        elif known[name]["kind"] == "json" and isinstance(value, str):
            try:
                parsed[name] = json.loads(value)
            except ValueError:
                raise DesktopError(f"{name}: enter valid JSON.") from None
    try:
        settings = DesktopSettings(
            _env_file=None,
            **{
                **defaults,
                **parsed,
                "bind_host": "127.0.0.1",
            },
        )
    except (ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            fields = [".".join(map(str, e["loc"])) or "settings" for e in exc.errors()]
            raise DesktopError("Check these settings: " + ", ".join(fields)) from None
        raise DesktopError("One or more settings are invalid.") from None
    for name in PATH_FIELDS:
        value = getattr(settings, name)
        if value is not None:
            path = Path(value).expanduser()
            if not path.is_absolute():
                raise DesktopError(f"{name}: choose an absolute folder or file path.")
            setattr(settings, name, path.resolve())
    if settings.backup_dir and settings.backup_dir != "off":
        path = Path(settings.backup_dir).expanduser()
        if not path.is_absolute():
            raise DesktopError("backup_dir: choose an absolute folder path.")
        settings.backup_dir = str(path.resolve())
    for name in (
        "speech_url", "ollama_url", "oxyy_url", "gateway_url", "reranker_url", "searxng_url"
    ):
        value = getattr(settings, name)
        if value:
            try:
                address = urlsplit(value)
                valid = (
                    address.scheme in {"http", "https"}
                    and address.hostname
                    and not address.username
                    and not address.password
                )
                _ = address.port
            except ValueError:
                valid = False
            if not valid:
                raise DesktopError(f"{name}: enter an HTTP or HTTPS address without credentials.")
    # Desktop always owns its loopback origin, even if imported allowed_hosts omits it.
    settings.allowed_hosts = list(
        dict.fromkeys(
            [
                "127.0.0.1",
                "localhost",
                *settings.allowed_hosts,
            ]
        )
    )
    normalized = settings.model_dump(mode="json")
    for name, field in known.items():
        if field["secret"]:
            secret = getattr(settings, name)
            normalized[name] = secret.get_secret_value() if secret else None
    return {name: value for name, value in normalized.items() if name not in OWNED}


def import_env(source: Path) -> dict:
    source = source.expanduser().resolve()
    raw = dotenv_values(source, interpolate=False)
    values = {}
    for name, field in DesktopSettings.model_fields.items():
        if name in OWNED:
            continue
        aliases = getattr(field.validation_alias, "choices", [])
        for alias in [*aliases, "ASSISTANT_" + name.upper()]:
            if alias in raw and raw[alias] is not None:
                values[name] = raw[alias]
                break
    for name in PATH_FIELDS | {"backup_dir"}:
        value = values.get(name)
        if value and not (name == "backup_dir" and value == "off"):
            path = Path(value).expanduser()
            values[name] = str(path if path.is_absolute() else source.parent / path)
    values.setdefault("data_dir", str(source.parent / "data"))
    return validate(values)


@contextlib.contextmanager
def data_lock(folder: Path):
    folder = folder.expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (folder / ".assistant-runtime.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DesktopError(
                "This assistant data folder is already in use. Stop its other installation first."
            ) from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def watch_parent(parent: int) -> None:
    def watch():
        while os.getppid() == parent:
            time.sleep(0.2)
        os._exit(0)

    threading.Thread(target=watch, name="desktop-parent", daemon=True).start()


def supervise(kind: str, payload: dict) -> int:
    """Reap the whole service group on native app death, signal, or service exit."""
    stopping = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())
    parent = os.getppid()
    child = subprocess.Popen(
        [sys.executable, "-m", "assistant.desktop", kind],
        stdin=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        child.stdin.write(json.dumps(payload).encode())
        child.stdin.close()
        while child.poll() is None and not stopping.is_set() and os.getppid() == parent:
            stopping.wait(0.2)
    finally:
        # Always clean descendants, even when the service leader exited first.
        with contextlib.suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            pass
        with contextlib.suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGKILL)
        child.wait()
    return child.returncode if child.returncode >= 0 else 1


def bind_listener(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("127.0.0.1", port))
        listener.listen(128)
    except OSError:
        listener.close()
        raise DesktopError(
            "Assistant port is already in use. Stop the other installation or choose another port."
        ) from None
    return listener


def create_desktop_app(settings: Settings, token: str):
    from fastapi.routing import APIRoute

    from assistant.app import create_app

    app = create_app(settings)

    def ready():
        return {"instance": token}

    # The ordinary application has a SPA catch-all: native readiness must precede it.
    app.router.routes.insert(
        0,
        APIRoute(
            "/desktop-ready",
            endpoint=ready,
            methods=["GET"],
            include_in_schema=False,
        ),
    )
    return app


def backend(payload: dict) -> None:
    import uvicorn

    from assistant.jobs.worker import run_worker

    values = validate(payload["settings"])
    settings = DesktopSettings(
        _env_file=None,
        **values,
        bind_host="127.0.0.1",
        web_dist=Path(payload["resources"]) / "web/dist",
    )
    # Reserve the port before migrations or a worker can dispatch existing jobs.
    with data_lock(settings.data_dir), bind_listener(settings.port) as listener:
        app = create_desktop_app(settings, payload["token"])

        stop = threading.Event()
        worker = threading.Thread(target=run_worker, args=(settings, stop), daemon=True)
        worker.start()
        try:
            uvicorn.run(
                app,
                fd=listener.fileno(),
                host="127.0.0.1",
                port=settings.port,
                workers=1,
                access_log=False,
            )
        finally:
            stop.set()
            worker.join(timeout=5)


@contextlib.contextmanager
def short_speech_data(source: Path):
    # eSpeak's native path buffer is 160 bytes in the bundled release. Resolve a
    # physical short copy, not a symlink that phonemizer would expand back again.
    with tempfile.TemporaryDirectory(prefix="pa-voice-", dir="/private/tmp") as folder:
        target = Path(folder) / "espeak-ng-data"
        shutil.copytree(source, target)
        yield target


def speech(payload: dict) -> None:
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        raise DesktopError(
            "The bundled speech runtime is missing "
            + ", ".join(missing)
            + ". Reinstall the complete Mac app."
        )
    import espeakng_loader
    import uvicorn

    original = espeakng_loader.get_data_path
    with short_speech_data(Path(original())) as dictionary:
        # Misaki configures phonemizer at import time, before the server loads a
        # model. Keep this process-local adapter ahead of the MLX server import.
        espeakng_loader.get_data_path = lambda: str(dictionary)
        try:
            from mlx_audio.server import app

            port = int(payload["port"])

            @app.get("/desktop-ready", include_in_schema=False)
            def ready():
                return {"instance": payload["token"]}

            uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)
        finally:
            espeakng_loader.get_data_path = original


def main() -> None:
    action = sys.argv[1] if len(sys.argv) > 1 else "schema"
    try:
        if action == "schema":
            result = schema()
        else:
            payload = json.load(sys.stdin)
            if action == "validate":
                result = validate(payload)
            elif action == "import":
                result = import_env(Path(payload["path"]))
            elif action == "supervise":
                raise SystemExit(supervise(sys.argv[2], payload))
            elif action in {"backend", "speech"}:
                {"backend": backend, "speech": speech}[action](payload)
                return
            else:
                raise DesktopError("Unknown desktop action.")
        print(json.dumps(result))
    except UnsupportedSchemaError as exc:
        print(f"Assistant database schema is incompatible: {exc}", file=sys.stderr)
        raise SystemExit(INCOMPATIBLE_SCHEMA_EXIT_STATUS) from None
    except DesktopError as exc:
        print(json.dumps({"error": str(exc)}))
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
