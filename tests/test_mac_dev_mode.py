"""scripts/mac_dev_mode.sh: point the Mac app at a source checkout, or back at its bundled copy."""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mac_dev_mode.sh"
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def run(support: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        env={"ASSISTANT_DESKTOP_HOME": str(support), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )


def checkout(root: Path) -> Path:
    (root / "src" / "assistant").mkdir(parents=True)
    (root / "src" / "assistant" / "__init__.py").write_text("")
    return root


def test_on_writes_the_checkout_path_and_off_removes_it(tmp_path):
    support, source = tmp_path / "support", checkout(tmp_path / "repo")
    assert "off" in run(support, "status").stdout
    done = run(support, "on", str(source))
    assert done.returncode == 0 and "Development mode on" in done.stdout
    assert (support / "dev-source.txt").read_text().strip() == str(source.resolve())
    assert str(source.resolve()) in run(support, "status").stdout
    assert run(support, "off").returncode == 0
    assert not (support / "dev-source.txt").exists()
    assert run(support, "off").returncode == 0  # already off is fine


def test_a_folder_that_is_not_a_checkout_is_refused_and_nothing_is_written(tmp_path):
    support = tmp_path / "support"
    refused = run(support, "on", str(tmp_path))
    assert refused.returncode == 1 and "not a checkout" in refused.stderr
    assert not (support / "dev-source.txt").exists()
    assert run(support, "bogus").returncode == 2
