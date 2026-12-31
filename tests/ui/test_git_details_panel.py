"""Bottom-panel Git details (read-only)."""
from __future__ import annotations

import subprocess

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.git_details_panel import GitDetailsPanel


def _init_repo(path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=path, check=True)
    (path / "a.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=path, check=True)
    (path / "a.py").write_text("print('changed')\n", encoding="utf-8")


def test_git_details_panel_shows_summary(qapp, tmp_path) -> None:
    try:
        _init_repo(tmp_path)
    except Exception as exc:  # pragma: no cover - git not installed
        pytest.skip(f"git unavailable: {exc}")
    panel = GitDetailsPanel()
    panel.set_root(str(tmp_path))
    panel.refresh()
    text = panel.body.toPlainText()
    assert "Changed files (1)" in text
    assert "a.py" in text
    assert "Recent commits:" in text
    assert "initial" in text
    assert "Git ·" in panel.summary_label.text()


def test_git_details_panel_handles_non_repo(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("aura.integrations.git.GitAdapter.is_repo", lambda self: False)
    panel = GitDetailsPanel()
    panel.set_root(str(tmp_path))
    panel.refresh()
    assert "not a Git repository" in panel.body.toPlainText()
