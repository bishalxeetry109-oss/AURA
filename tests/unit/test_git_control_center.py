"""Unit tests for Git Control Center branch/remote operations."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aura.integrations.git import GitAdapter, GitError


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


def _commit_file(repo: Path, name: str, content: str, message: str) -> None:
    (repo / name).write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-qm", message], cwd=repo, capture_output=True, check=True
    )


def test_current_branch_reports_branch_name(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    assert adapter.current_branch() in {"master", "main", "trunk", "develop"}


def test_create_switch_and_rename_branch(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)

    adapter.create_branch("feature-x")
    adapter.rename_branch("feature-x", "feature-y")
    assert "feature-y" in adapter.branches()
    adapter.switch_branch("feature-y")
    assert adapter.current_branch() == "feature-y"


def test_delete_branch_removes_merged_branch(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    original = adapter.current_branch()
    adapter.create_branch("tmp-branch")
    adapter.switch_branch("tmp-branch")
    adapter.switch_branch(original)
    adapter.delete_branch("tmp-branch")
    assert "tmp-branch" not in adapter.branches()


def test_delete_unmerged_branch_raises(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    original = adapter.current_branch()
    adapter.create_branch("unmerged")
    adapter.switch_branch("unmerged")
    _commit_file(repo, "b.txt", "two\n", "second")
    adapter.switch_branch(original)
    with pytest.raises(GitError):
        adapter.delete_branch("unmerged")


def test_delete_current_branch_raises(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    current = adapter.current_branch()
    with pytest.raises(GitError):
        adapter.delete_branch(current)


def test_remotes_empty_without_remote(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    assert adapter.remotes() == []
    adapter.fetch()


def test_push_without_remote_raises(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    with pytest.raises(GitError):
        adapter.push()


def test_rename_current_branch_raises(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    current = adapter.current_branch()
    with pytest.raises(GitError):
        adapter.rename_branch(current, "renamed-current")


def test_stage_unstage_and_commit(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)

    (repo / "b.txt").write_text("new\n", encoding="utf-8")
    adapter.stage(["b.txt"])
    status = adapter.status()
    staged = [e for e in status.entries if e.index_status not in (" ", "?")]
    assert [e.path for e in staged] == ["b.txt"]

    adapter.unstage(["b.txt"])
    status = adapter.status()
    staged = [e for e in status.entries if e.index_status not in (" ", "?")]
    assert staged == []

    adapter.stage_all()
    short = adapter.commit("add b.txt")
    assert short
    status = adapter.status()
    assert status.entries == []
    subjects = [c["subject"] for c in adapter.log(5)]
    assert "add b.txt" in subjects


def test_commit_requires_message(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    with pytest.raises(GitError):
        adapter.commit("   ")


def test_stage_requires_paths(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    with pytest.raises(GitError):
        adapter.stage([])


def test_branch_overview_lists_local_and_current(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "a.txt", "one\n", "init")
    adapter = GitAdapter(repo)
    adapter.create_branch("feature-z")
    overview = adapter.branch_overview()
    assert overview["current"] in {"master", "main", "trunk", "develop"}
    assert "feature-z" in overview["local"]
    assert overview["remote"] == []
