from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication, QTextCursor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_find_in_files_prefills_selection(qapp, tmp_path: Path):
    target = tmp_path / "sample.py"
    target.write_text("needle_value = 1\n", encoding="utf-8")
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    editor = win._active_editor()
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(len("needle_value"), QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    win._find_selection_in_files()
    assert win.search_panel.query_edit.text() == "needle_value"
    win.close()
