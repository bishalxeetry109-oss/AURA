"""Packaging manifest guarantees for installable builds."""
from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_readme_exists_for_package_metadata() -> None:
    readme = ROOT / "README.md"
    assert readme.is_file()
    assert len(readme.read_text(encoding="utf-8").strip()) > 200


def test_pyproject_packages_ui_assets() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package_data = data["tool"]["setuptools"]["package-data"]
    patterns = package_data["aura"]
    assert any("ui/assets" in pattern for pattern in patterns)
    assets = ROOT / "src" / "aura" / "ui" / "assets"
    assert (assets / "kali.svg").is_file()
    assert (assets / "monaco" / "index.html").is_file()
    assert (assets / "monaco" / "monaco.js").is_file()
    assert (ROOT / "src" / "aura" / "core" / "node_debug_bridge.js").is_file()
    assert any("core/*.js" in pattern for pattern in patterns)
