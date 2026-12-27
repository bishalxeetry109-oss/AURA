"""Unit tests for the auto-verify loop decision logic."""
from __future__ import annotations

from pathlib import Path
from subprocess import CompletedProcess

import pytest

from aura.core.verify_loop import (
    compact_failures,
    failure_signature,
    git_changed_paths,
    model_check_failure,
    next_verify_action,
)


def test_failure_signature_empty() -> None:
    assert failure_signature("") == ""
    assert failure_signature("tests passed") == ""


def test_failure_signature_stable() -> None:
    out = (
        "FAILED tests/unit/test_foo.py::test_bar - assert\n"
        "FAILED tests/unit/test_foo.py::test_bar - assert\n"
    )
    sig = failure_signature(out)
    assert sig == failure_signature(out)  # deterministic
    assert len(sig) == 16


def test_compact_failures_tail_bounded() -> None:
    long_output = "x\n" * 10000 + "short test summary info\nFAILED test_x.py::test_y\n"
    compact = compact_failures(long_output, limit=200)
    assert len(compact) <= 200
    assert "FAILED test_x.py::test_y" in compact


def test_next_verify_action_pass() -> None:
    action, reason = next_verify_action(
        exit_code=0, retries_used=0, max_retries=3, signature="", last_signature=""
    )
    assert action == "pass"
    assert reason == ""


def test_next_verify_action_retry() -> None:
    action, reason = next_verify_action(
        exit_code=1, retries_used=0, max_retries=3, signature="abc", last_signature=""
    )
    assert action == "retry"
    assert reason == ""


def test_next_verify_action_stop_cap() -> None:
    action, reason = next_verify_action(
        exit_code=1, retries_used=3, max_retries=3, signature="abc", last_signature=""
    )
    assert action == "stop"
    assert "3 fix attempt(s)" in reason


def test_next_verify_action_stop_identical() -> None:
    action, reason = next_verify_action(
        exit_code=1,
        retries_used=0,
        max_retries=3,
        signature="same",
        last_signature="same",
    )
    assert action == "stop"
    assert "identical failures repeated" in reason


def test_git_changed_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Not a git repo -> empty list
    fake = CompletedProcess(["git", "status", "--porcelain"], 0, "", "")
    monkeypatch.setattr("aura.core.verify_loop.subprocess.run", lambda *a, **k: fake)
    assert git_changed_paths(tmp_path) == []


def test_git_changed_paths_parses_porcelain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = (
        " M src/aura/core/verify_loop.py\n"
        "?? tests/unit/test_new.py\n"
        "A  src/aura/ui/main_window.py\n"
        "D  old_file.py\n"
        "R  old_name.py -> new_name.py\n"
    )
    fake = CompletedProcess(["git", "status", "--porcelain"], 0, out, "")
    monkeypatch.setattr("aura.core.verify_loop.subprocess.run", lambda *a, **k: fake)
    paths = git_changed_paths(tmp_path)
    assert "src/aura/core/verify_loop.py" in paths
    assert "tests/unit/test_new.py" in paths
    assert "src/aura/ui/main_window.py" in paths
    assert "old_file.py" in paths
    assert "new_name.py" in paths
    assert "old_name.py" not in paths


def test_model_check_failure_matches_workspace_and_time(tmp_path: Path) -> None:
    payload = {
        "workspace": str(tmp_path),
        "command": "pytest -q",
        "exit_code": 1,
        "ok": False,
        "output": "1 failed",
        "updated_at": 100.0,
    }
    assert model_check_failure(payload, tmp_path, since=50.0) == (1, "pytest -q", "1 failed")
    assert model_check_failure(payload, tmp_path, since=200.0) is None
    assert model_check_failure(payload, tmp_path / "other", since=0.0) is None
    assert model_check_failure({**payload, "ok": True}, tmp_path, since=0.0) is None
    assert model_check_failure("nonsense", tmp_path, since=0.0) is None
