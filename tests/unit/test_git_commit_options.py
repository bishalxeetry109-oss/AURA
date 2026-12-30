"""GitAdapter.commit supports ``--amend`` and ``--signoff``."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aura.integrations.git import GitAdapter


def _git_available() -> bool:
    try:
        subprocess.run(["git", "--version"], capture_output=True, check=True)
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _git_available(), reason="git not installed")


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    run = lambda *a: subprocess.run(  # noqa: E731
        ["git", *a], cwd=path, capture_output=True, check=True, text=True
    )
    run("init", "-q")
    run("config", "user.email", "test@example.com")
    run("config", "user.name", "Test")
    run("config", "commit.gpgsign", "false")
    return path


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, check=True, text=True
    ).stdout.strip()


def test_amend_replaces_head_without_adding_a_commit(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    (repo / "a.txt").write_text("one\n", encoding="utf-8")
    adapter = GitAdapter(repo)
    adapter.stage(["a.txt"])
    first = adapter.commit("first")

    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    adapter.stage(["a.txt"])
    second = adapter.commit("second amended", amend=True)

    assert first != second
    assert _git(repo, "rev-list", "--count", "HEAD") == "1"
    assert _git(repo, "log", "-1", "--format=%s") == "second amended"


def test_signoff_appends_trailer(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    (repo / "a.txt").write_text("one\n", encoding="utf-8")
    adapter = GitAdapter(repo)
    adapter.stage(["a.txt"])
    adapter.commit("signed commit", signoff=True)

    body = _git(repo, "log", "-1", "--format=%B")
    assert "Signed-off-by: Test <test@example.com>" in body
