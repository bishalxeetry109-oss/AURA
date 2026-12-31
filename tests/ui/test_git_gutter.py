import os
import subprocess
import time
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.code_editor import CodeEditor


def _wait_for_git_baseline(editor: CodeEditor, qapp) -> None:
    deadline = time.monotonic() + 10.0
    while editor._git_baseline is None and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()


@pytest.fixture(scope="session")
def qapp():
    from aura.ui.qt import QApplication

    return QApplication.instance() or QApplication([])


def _git_repo(tmp_path: Path) -> None:
    env = {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "PATH": os.environ.get("PATH", ""),
    }
    try:
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, env=env, check=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not installed")
    target = tmp_path / "app.py"
    target.write_text("one = 1\ntwo = 2\nthree = 3\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, env=env, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, env=env, check=True)


def test_editor_git_gutter_marks_changes(qapp, tmp_path: Path) -> None:
    _git_repo(tmp_path)
    target = tmp_path / "app.py"
    editor = CodeEditor(str(target), engine="native", workspace_root=str(tmp_path))
    _wait_for_git_baseline(editor, qapp)
    widget = editor.editor
    assert widget.git_diff_markers() == {}
    editor.set_text("one = 1\ntwo = 22\nthree = 3\nfour = 4\n")
    editor._update_git_markers()
    markers = widget.git_diff_markers()
    assert markers.get(2) == "modified"
    assert markers.get(4) == "added"
    editor.set_text("one = 1\ntwo = 2\nthree = 3\n")
    editor._update_git_markers()
    assert widget.git_diff_markers() == {}
    editor.close()


def test_editor_git_gutter_untracked_file(qapp, tmp_path: Path) -> None:
    _git_repo(tmp_path)
    target = tmp_path / "new_file.py"
    target.write_text("alpha = 1\nbeta = 2\n", encoding="utf-8")
    editor = CodeEditor(str(target), engine="native", workspace_root=str(tmp_path))
    _wait_for_git_baseline(editor, qapp)
    markers = editor.editor.git_diff_markers()
    assert markers.get(1) == "added"
    assert markers.get(2) == "added"
    editor.close()
