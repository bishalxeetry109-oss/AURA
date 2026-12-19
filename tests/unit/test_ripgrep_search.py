"""Unit tests for the ripgrep-backed code search backend."""
from __future__ import annotations

from pathlib import Path

import pytest

from aura.core.ripgrep_search import SearchHit, ripgrep_search


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text(
        "def hello():\n    return 'world'\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text("# Hello World\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("nothing here\n", encoding="utf-8")
    return tmp_path


def test_finds_lines(workspace: Path) -> None:
    hits = ripgrep_search(workspace, "hello", limit=20)
    paths = {h.path for h in hits}
    assert "src/app.py" in paths
    assert "README.md" in paths


def test_respects_limit(workspace: Path) -> None:
    hits = ripgrep_search(workspace, "hello", limit=1)
    assert len(hits) == 1


def test_no_matches(workspace: Path) -> None:
    hits = ripgrep_search(workspace, "zzz_nope_xyz", limit=20)
    assert hits == []


def test_empty_query(workspace: Path) -> None:
    hits = ripgrep_search(workspace, "", limit=20)
    assert hits == []


def test_hit_fields(workspace: Path) -> None:
    hits = ripgrep_search(workspace, "hello", limit=20)
    app_hits = [h for h in hits if h.path == "src/app.py"]
    assert app_hits
    hit = app_hits[0]
    assert isinstance(hit, SearchHit)
    assert hit.line >= 1
    assert hit.text
    assert isinstance(hit.path, str)


def test_ignores_binary_ish_large_file(workspace: Path) -> None:
    big = workspace / "big.bin"
    big.write_bytes(b"\x00" * 1000)
    hits = ripgrep_search(workspace, "hello", limit=20)
    paths = {h.path for h in hits}
    assert "big.bin" not in paths
