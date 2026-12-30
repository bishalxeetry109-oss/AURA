"""Build the project wheel and verify that runtime assets are packaged.

Usage:
    python scripts/check_wheel.py
Exit code is non-zero when the wheel is missing assets required by the UI.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_FILES = (
    "aura/core/node_debug_bridge.js",
    "aura/core/node_debug_exit_hook.js",
    "aura/ui/assets/kali.svg",
    "aura/ui/assets/monaco/index.html",
)
MIN_ASSET_FILES = 100


def _build_wheel(source: Path, target: Path) -> Path:
    result = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", str(source), "--no-deps", "--wheel-dir", str(target)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise SystemExit(result.returncode)
    wheels = sorted(target.glob("*.whl"))
    if not wheels:
        raise SystemExit("no wheel was produced")
    return wheels[-1]


def main() -> int:
    readme = ROOT / "README.md"
    if not readme.is_file() or len(readme.read_text(encoding="utf-8").strip()) < 200:
        print("FAIL: README.md is missing or empty")
        return 1
    with tempfile.TemporaryDirectory(prefix="kali-wheel-check-") as raw_stage:
        stage = Path(raw_stage)
        shutil.copy2(ROOT / "pyproject.toml", stage / "pyproject.toml")
        shutil.copy2(readme, stage / "README.md")
        shutil.copytree(
            ROOT / "src",
            stage / "src",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info"),
        )
        wheel = _build_wheel(stage, stage / "dist")
        with zipfile.ZipFile(wheel) as archive:
            names = set(archive.namelist())
            assets = sorted(name for name in names if name.startswith("aura/ui/assets/"))
            missing = [name for name in REQUIRED_FILES if name not in names]
            metadata = next((name for name in names if name.endswith(".dist-info/METADATA")), "")
            description = archive.read(metadata).decode("utf-8", errors="replace") if metadata else ""
    print(f"Wheel: {wheel.name} ({len(names)} files, {len(assets)} asset files)")
    if missing:
        print("FAIL: missing required assets: " + ", ".join(missing))
        return 1
    if len(assets) < MIN_ASSET_FILES:
        print(f"FAIL: expected at least {MIN_ASSET_FILES} asset files, found {len(assets)}")
        return 1
    if len(description) < 200:
        print("FAIL: wheel metadata does not include the README description")
        return 1
    print("PASS: wheel contains UI assets and README metadata")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
