"""Launch-time workspace resolution for `python -m aura`."""
from __future__ import annotations

from aura.app import resolve_workspace_arg


def test_resolve_workspace_arg_picks_existing_directory(tmp_path) -> None:
    assert resolve_workspace_arg([str(tmp_path)]) == str(tmp_path.resolve())


def test_resolve_workspace_arg_skips_flags_and_missing_paths(tmp_path) -> None:
    missing = tmp_path / "missing"
    assert resolve_workspace_arg(["--reload", str(missing)]) == ""
    assert resolve_workspace_arg(["--flag", str(tmp_path)]) == str(tmp_path.resolve())
