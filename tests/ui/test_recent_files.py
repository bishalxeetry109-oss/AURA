from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_recent_files_are_tracked_and_listed(qapp, tmp_path: Path):
    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("a = 1\n", encoding="utf-8")
    second.write_text("b = 2\n", encoding="utf-8")
    win = _window(tmp_path)
    win.editor_tabs.open_file(str(first))
    win.editor_tabs.open_file(str(second))
    qapp.processEvents()
    recents = win.state.config_service.config.recent_files
    assert recents[:2] == [str(second), str(first)]

    win.editor_tabs.open_file(str(first))
    qapp.processEvents()
    assert win.state.config_service.config.recent_files[0] == str(first)

    win._rebuild_recent_menu()
    entries = [
        action
        for action in win._open_recent_menu.actions()
        if action.toolTip() == str(first)
    ]
    assert entries
    assert "first.py" in entries[0].text()
    win.editor_tabs.close_all(force=True)
    entries[0].trigger()
    qapp.processEvents()
    editor = win._active_editor()
    assert editor is not None and editor.path == str(first.resolve())

    win._clear_recent_workspaces()
    assert win.state.config_service.config.recent_files == []
    text_actions = [a.text() for a in win._open_recent_menu.actions()]
    assert "Recent Files" not in text_actions
    win.editor_tabs.close_all(force=True)
    win.close()
