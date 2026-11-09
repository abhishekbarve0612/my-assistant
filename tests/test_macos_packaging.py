"""Packaging must not carry a checkout's secrets or depend on its virtualenv."""

from pathlib import Path

import pytest
from build_macos import check_links, copy_application, copy_packages


def test_application_copy_is_allowlisted_and_keeps_runtime_resources(tmp_path):
    source = tmp_path / "source"
    for file in [
        "src/assistant/agent/prompts/test.md",
        "src/chatty/__init__.py",
        "web/dist/index.html",
        "practice/example/code/app.py",
        ".env",
        "data/assistant.sqlite3",
        "client_secret.json",
    ]:
        path = source / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("test")
    target = tmp_path / "app"
    copy_application(source, target)
    assert (target / "src/assistant/agent/prompts/test.md").is_file()
    assert (target / "web/dist/index.html").is_file()
    assert (target / "practice/example/code/app.py").is_file()
    assert not (target / ".env").exists()
    assert not (target / "data").exists()
    assert not (target / "client_secret.json").exists()


def test_package_copy_drops_editable_checkout_paths_and_bytecode(tmp_path):
    source = tmp_path / "site"
    source.mkdir()
    (source / "_assistant.pth").write_text("/some/private/checkout/src")
    (source / "module.py").write_text("value = 1")
    (source / "__pycache__").mkdir()
    (source / "__pycache__/module.pyc").write_bytes(b"cache")
    target = tmp_path / "site-copy"
    copy_packages(source, target)
    assert (target / "module.py").read_text() == "value = 1"
    assert not (target / "_assistant.pth").exists()
    assert not (target / "__pycache__").exists()


def test_external_symlinks_are_rejected_but_relative_internal_links_relocate(tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "real").write_text("runtime")
    (bundle / "relative").symlink_to("real")
    check_links(bundle)
    (bundle / "external").symlink_to(Path("/usr/bin/python3"))
    with pytest.raises(ValueError, match="outside"):
        check_links(bundle)
