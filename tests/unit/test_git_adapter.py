"""Unit tests for the subprocess-based Git adapter."""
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


def test_is_repo_true_and_false(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    assert GitAdapter(repo).is_repo() is True

    # A subdirectory of a real repo still counts as inside the work tree,
    # so the negative case must live outside any repo.
    plain = tmp_path / "plain"
    plain.mkdir()
    adapter = GitAdapter(plain)
    if adapter.is_repo():
        pytest.skip("temp directory is nested inside a git repository")
    assert adapter.is_repo() is False


def test_status_reports_untracked_and_modified(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    (repo / "tracked.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, capture_output=True, check=True)

    (repo / "tracked.txt").write_text("one\ntwo\n", encoding="utf-8")
    (repo / "fresh.txt").write_text("new\n", encoding="utf-8")

    status = GitAdapter(repo).status()
    paths = {e.path for e in status.entries}
    assert "tracked.txt" in paths
    assert "fresh.txt" in paths
    assert status.branch  # a branch name should be parsed


def test_diff_shows_change(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    f = repo / "a.txt"
    f.write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, capture_output=True, check=True)

    f.write_text("hello\nworld\n", encoding="utf-8")
    diff = GitAdapter(repo).diff("a.txt")
    assert "+world" in diff


def test_log_returns_commits(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    (repo / "a.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-qm", "first commit"],
        cwd=repo, capture_output=True, check=True,
    )

    entries = GitAdapter(repo).log(5)
    assert len(entries) >= 1
    assert entries[0]["subject"] == "first commit"
    assert len(entries[0]["hash"]) == 40


def test_status_degrades_gracefully_outside_repo(tmp_path: Path) -> None:
    """The Git panel must not crash when a folder isn't a repo."""
    plain = tmp_path / "plain"
    plain.mkdir()
    adapter = GitAdapter(plain)
    if adapter.is_repo():
        pytest.skip("temp directory is nested inside a git repository")
    status = adapter.status()
    assert status.entries == []
    assert "not a git repository" in status.branch


def _repo_with_commit(path: Path) -> Path:
    repo = _init_repo(path)
    (repo / "tracked.txt").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, capture_output=True, check=True)
    return repo


def test_worktree_add_list_remove(tmp_path: Path) -> None:
    repo = _repo_with_commit(tmp_path / "repo")
    adapter = GitAdapter(repo)
    target = tmp_path / "wt-task1"

    created = adapter.add_worktree(target, branch="task/one")
    assert Path(created) == target
    assert (target / "tracked.txt").read_text(encoding="utf-8") == "hello\n"
    assert "task/one" in adapter.branches()

    worktrees = adapter.worktrees()
    assert len(worktrees) == 2
    linked = [w for w in worktrees if w.branch == "task/one"]
    assert len(linked) == 1
    assert Path(linked[0].path) == target
    assert linked[0].head

    adapter.remove_worktree(target, delete_branch=True)
    assert not target.exists()
    assert "task/one" not in adapter.branches()
    assert len(adapter.worktrees()) == 1


def test_worktree_dirty_remove_requires_force(tmp_path: Path) -> None:
    repo = _repo_with_commit(tmp_path / "repo")
    adapter = GitAdapter(repo)
    target = tmp_path / "wt-dirty"
    adapter.add_worktree(target, branch="task/dirty")
    (target / "tracked.txt").write_text("changed\n", encoding="utf-8")

    with pytest.raises(GitError):
        adapter.remove_worktree(target)
    assert target.exists()

    adapter.remove_worktree(target, force=True)
    assert not target.exists()


def test_split_diff_hunks_keeps_header_and_splits_markers() -> None:
    from aura.integrations.git import split_diff_hunks

    diff = (
        "diff --git a/f.py b/f.py\n"
        "index 111..222 100644\n"
        "--- a/f.py\n"
        "+++ b/f.py\n"
        "@@ -1,3 +1,4 @@\n"
        " a\n"
        "+b\n"
        " c\n"
        "@@ -10,2 +11,3 @@ def g():\n"
        " x\n"
        "+y\n"
        " z\n"
    )
    header, hunks = split_diff_hunks(diff)
    assert header.startswith("diff --git")
    assert "@@" not in header
    assert len(hunks) == 2
    assert hunks[0].startswith("@@ -1,3")
    assert hunks[1].startswith("@@ -10,2")
    # Header + all hunks reconstructs the original diff exactly.
    assert header + "".join(hunks) == diff


def test_apply_index_patch_stages_and_unstages_selected_hunks(tmp_path: Path) -> None:
    repo = _repo_with_commit(tmp_path / "repo")
    adapter = GitAdapter(repo)
    target = repo / "tracked.txt"
    # Multi-line file so two distant edits produce two separate hunks.
    target.write_text("".join(f"line {i}\n" for i in range(40)), encoding="utf-8")
    subprocess.run(["git", "add", "tracked.txt"], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-qm", "bulk"], cwd=repo, capture_output=True, check=True)
    lines = target.read_text(encoding="utf-8").splitlines()
    lines[0] = "changed-top"
    lines[-1] = "changed-bottom"
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    diff_text = subprocess.run(
        ["git", "diff", "--", "tracked.txt"], cwd=repo, capture_output=True, check=True, text=True
    ).stdout
    from aura.integrations.git import split_diff_hunks

    header, hunks = split_diff_hunks(diff_text)
    assert len(hunks) == 2

    # Stage only the first hunk (the top edit).
    adapter.apply_index_patch(header + hunks[0])
    staged_diff = subprocess.run(
        ["git", "diff", "--cached", "--", "tracked.txt"], cwd=repo, capture_output=True, check=True, text=True
    ).stdout
    assert "changed-top" in staged_diff
    assert "changed-bottom" not in staged_diff
    remaining = subprocess.run(
        ["git", "diff", "--", "tracked.txt"], cwd=repo, capture_output=True, check=True, text=True
    ).stdout
    assert "changed-bottom" in remaining
    assert "changed-top" not in remaining

    # Reverse-apply unstages it again.
    adapter.apply_index_patch(header + hunks[0], reverse=True)
    staged_diff = subprocess.run(
        ["git", "diff", "--cached", "--", "tracked.txt"], cwd=repo, capture_output=True, check=True, text=True
    ).stdout
    assert "changed-top" not in staged_diff


def test_discard_changes_restores_tracked_and_removes_untracked(tmp_path: Path) -> None:
    repo = _repo_with_commit(tmp_path / "repo")
    adapter = GitAdapter(repo)
    target = repo / "tracked.txt"
    original = target.read_text(encoding="utf-8")
    target.write_text(original + "changed\n", encoding="utf-8")
    subprocess.run(["git", "add", "tracked.txt"], cwd=repo, capture_output=True, check=True)
    adapter.discard_changes("tracked.txt")
    assert target.read_text(encoding="utf-8") == original

    fresh = repo / "fresh.txt"
    fresh.write_text("new\n", encoding="utf-8")
    adapter.discard_changes("fresh.txt")
    assert not fresh.exists()


def test_stash_pop_by_index(tmp_path: Path) -> None:
    repo = _repo_with_commit(tmp_path / "repo")
    adapter = GitAdapter(repo)
    target = repo / "tracked.txt"
    original = target.read_text(encoding="utf-8")
    target.write_text(original + "change1\n", encoding="utf-8")
    adapter.stash_push("first")
    target.write_text(original + "change2\n", encoding="utf-8")
    adapter.stash_push("second")
    assert len(adapter.stash_list()) == 2
    adapter.stash_pop(1)
    assert "change1" in target.read_text(encoding="utf-8")
    assert len(adapter.stash_list()) == 1


def test_stash_push_list_and_pop(tmp_path: Path) -> None:
    repo = _repo_with_commit(tmp_path / "repo")
    adapter = GitAdapter(repo)
    target = repo / "tracked.txt"
    original = target.read_text(encoding="utf-8")
    target.write_text(original + "dirty change\n", encoding="utf-8")

    adapter.stash_push("wip work")
    stashes = adapter.stash_list()
    assert len(stashes) == 1
    assert "wip work" in stashes[0]
    assert target.read_text(encoding="utf-8") == original

    adapter.stash_pop()
    assert adapter.stash_list() == []
    assert "dirty change" in target.read_text(encoding="utf-8")
