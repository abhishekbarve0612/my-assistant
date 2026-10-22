import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings

ROOT = Path(__file__).resolve().parents[1]
PROVIDER_ENV = ("ANTHROPIC_API_KEY", "ASSISTANT_ANTHROPIC_API_KEY", "ASSISTANT_PROVIDER_MODE")


def test_demo_boot_needs_no_credentials(tmp_path, monkeypatch):
    for name in PROVIDER_ENV:
        monkeypatch.delenv(name, raising=False)
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "provider_mode": "demo"}


def test_settings_defaults(tmp_path):
    settings = Settings(data_dir=tmp_path)
    assert settings.provider_mode == "demo"
    assert settings.timezone == "Asia/Kolkata"
    assert settings.bind_host == "127.0.0.1"


def test_invalid_timezone_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        Settings(data_dir=tmp_path, timezone="Mars/Olympus")


def test_import_excludes_personal_and_generated_data():
    manifest = json.loads((ROOT / "docs/architecture/source-manifest.json").read_text())
    excluded = set(manifest["excluded_parts"])
    for part in (".git", ".env", "data", "node_modules", "dist", ".next", ".content"):
        assert part in excluded
    for entry in manifest["files"]:
        parts = Path(entry["source"]).parts
        assert not excluded.intersection(parts), entry["source"]
        assert not any(p.startswith(".env") for p in parts)


def test_importer_rejects_excluded_paths():
    spec = importlib.util.spec_from_file_location("importer", ROOT / "scripts/import-foundation.py")
    importer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(importer)
    assert importer.is_excluded("data/chatty.sqlite3")
    assert importer.is_excluded("web/node_modules/react/index.js")
    assert importer.is_excluded(".env.local")
    assert not importer.is_excluded("src/chatty/pricing.py")


def test_chatty_allowlist():
    """Only the allowlisted Chatty modules exist, and importing the app loads no companion code."""
    present = sorted(
        str(p.relative_to(ROOT / "src/chatty")) for p in (ROOT / "src/chatty").rglob("*.py")
    )
    assert present == [
        "__init__.py",
        "pricing.py",
        "providers/__init__.py",
        "providers/anthropic_provider.py",
        "providers/base.py",
        "providers/catalog.py",
        "providers/openai_compat.py",
    ]
    code = (
        "import sys, assistant.app, assistant.__main__; "
        "bad = [m for m in ('chatty.personas', 'chatty.store', 'chatty.memory', 'chatty.dreams') "
        "if m in sys.modules]; print(bad)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_api_key_in_dotenv_is_secret(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=sk-from-dotenv\n")
    settings = Settings(_env_file=env, data_dir=tmp_path)
    assert settings.anthropic_api_key.get_secret_value() == "sk-from-dotenv"
    assert "sk-from-dotenv" not in repr(settings)
