import subprocess
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.integrations.git import GitAdapter
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication


def _git_available() -> bool:
    try:
        subprocess.run(["git", "--version"], capture_output=True, check=True)
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _git_available(), reason="git not installed")


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    for args in (
        ["init", "-q"],
        ["config", "user.email", "test@example.com"],
        ["config", "user.name", "Test"],
        ["config", "commit.gpgsign", "false"],
    ):
        subprocess.run(["git", *args], cwd=path, capture_output=True, check=True)
    (path / "a.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=path, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=path, capture_output=True, check=True)
    subprocess.run(["git", "branch", "feature"], cwd=path, capture_output=True, check=True)
    return path


def test_status_branch_switch(qapp, tmp_path: Path):
    repo = _repo(tmp_path / "repo")
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    win.git_panel.set_cwd(str(repo))
    win._switch_branch_from_status("feature")
    assert GitAdapter(repo).current_branch() == "feature"
    win._create_branch_from_status("new-feature")
    assert GitAdapter(repo).current_branch() == "new-feature"
    assert "new-feature" in GitAdapter(repo).branches()
    win._rename_branch_from_status("renamed-feature")
    assert GitAdapter(repo).current_branch() == "renamed-feature"
    assert "renamed-feature" in GitAdapter(repo).branches()
    GitAdapter(repo).create_branch("temp-branch")
    win._delete_branch_from_status("temp-branch")
    assert "temp-branch" not in GitAdapter(repo).branches()
    win.close()
