"""The version number is written in several files. They must agree before a release."""

import json
import re
from pathlib import Path

import novel_os
from server.main import VERSION

ROOT = Path(__file__).resolve().parents[1]


def _json(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _match(path: str, pattern: str) -> str:
    found = re.search(pattern, (ROOT / path).read_text(encoding="utf-8"), re.M)
    assert found, f"no version in {path}"
    return found.group(1)


def test_every_file_has_the_same_version():
    crate = _match("desktop/src-tauri/Cargo.toml", r'^name = "([^"]+)"')
    versions = {
        "novel_os/__init__.py": novel_os.__version__,
        "server/main.py": VERSION,
        "pyproject.toml": _match("pyproject.toml", r'^version = "([^"]+)"'),
        "desktop/src-tauri/Cargo.toml": _match("desktop/src-tauri/Cargo.toml", r'^version = "([^"]+)"'),
        "desktop/src-tauri/Cargo.lock": _match("desktop/src-tauri/Cargo.lock", rf'name = "{crate}"\nversion = "([^"]+)"'),
        "desktop/src-tauri/tauri.conf.json": _json("desktop/src-tauri/tauri.conf.json")["version"],
    }
    for app in ("web", "desktop"):
        versions[f"{app}/package.json"] = _json(f"{app}/package.json")["version"]
        lock = _json(f"{app}/package-lock.json")
        versions[f"{app}/package-lock.json"] = lock["version"]
        versions[f"{app}/package-lock.json root"] = lock["packages"][""]["version"]
    assert len(set(versions.values())) == 1, versions


def test_the_changelog_has_an_entry_for_this_version():
    assert f"## [{VERSION}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
