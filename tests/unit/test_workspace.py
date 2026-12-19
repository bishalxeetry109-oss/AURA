"""Unit tests for multi-root WorkspaceManager."""
from __future__ import annotations

from pathlib import Path

import pytest

from aura.core.workspace import WorkspaceManager


def test_single_root_backward_compatible(tmp_path: Path) -> None:
    ws = WorkspaceManager()
    ws.open(str(tmp_path))
    assert ws.root == tmp_path.resolve()
    assert len(ws.roots) == 1
    assert ws.primary == tmp_path.resolve()


def test_multiple_roots(tmp_path: Path) -> None:
    ws = WorkspaceManager()
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()

    ws.open(str(root_a))
    ws.open(str(root_b), primary=False)

    assert len(ws.roots) == 2
    assert ws.root == root_a.resolve()  # primary unchanged
    assert root_a.resolve() in ws.roots
    assert root_b.resolve() in ws.roots


def test_close_specific_root(tmp_path: Path) -> None:
    ws = WorkspaceManager()
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()

    ws.open(str(root_a))
    ws.open(str(root_b), primary=False)
    ws.close(str(root_a))

    assert root_a.resolve() not in ws.roots
    assert root_b.resolve() in ws.roots
    assert ws.root == root_b.resolve()  # primary switches to remaining root


def test_close_all(tmp_path: Path) -> None:
    ws = WorkspaceManager()
    root_a = tmp_path / "a"
    root_a.mkdir()
    ws.open(str(root_a))
    ws.close_all()
    assert ws.roots == []
    assert ws.root is None


def test_resolve_within_any_root(tmp_path: Path) -> None:
    ws = WorkspaceManager()
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()
    (root_a / "file.txt").write_text("x")

    ws.open(str(root_a))
    ws.open(str(root_b), primary=False)

    resolved = ws.resolve(str(root_a / "file.txt"))
    assert resolved == (root_a / "file.txt").resolve()


def test_resolve_outside_workspace_raises(tmp_path: Path) -> None:
    ws = WorkspaceManager()
    root_a = tmp_path / "a"
    root_a.mkdir()
    ws.open(str(root_a))

    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(PermissionError):
        ws.resolve(str(outside / "file.txt"))


def test_root_for_path(tmp_path: Path) -> None:
    ws = WorkspaceManager()
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()

    ws.open(str(root_a))
    ws.open(str(root_b), primary=False)

    assert ws.root_for_path(str(root_a / "x.py")) == root_a.resolve()
    assert ws.root_for_path(str(root_b / "y.py")) == root_b.resolve()
    assert ws.root_for_path(str(tmp_path / "other" / "z.py")) is None


def test_open_nonexistent_raises(tmp_path: Path) -> None:
    ws = WorkspaceManager()
    with pytest.raises(ValueError):
        ws.open(str(tmp_path / "does_not_exist"))
