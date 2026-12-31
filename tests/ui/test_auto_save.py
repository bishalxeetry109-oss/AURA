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


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_auto_save_off_leaves_file_untouched(qapp, tmp_path: Path):
    target = tmp_path / "note.py"
    target.write_bytes(b"x = 1\n")
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    editor = win._active_editor()
    cursor = editor.editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertText("y = 2\n")
    assert editor.is_dirty()
    win._auto_save_now()
    assert target.read_bytes() == b"x = 1\n"
    assert editor.is_dirty()
    win.editor_tabs.save_editor(editor)
    win.close()


def test_auto_save_writes_dirty_file_when_enabled(qapp, tmp_path: Path):
    target = tmp_path / "note.py"
    target.write_bytes(b"x = 1\n")
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    editor = win._active_editor()
    cursor = editor.editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertText("y = 2\n")
    win._set_auto_save(True)
    assert win._auto_save_action.isChecked()
    win._auto_save_now()
    assert target.read_bytes().endswith(b"y = 2\n")
    assert not editor.is_dirty()
    assert win.state.config_service.config.editor.auto_save is True
    saved_config = win.state.config_service.path.read_text(encoding="utf-8")
    assert "auto_save" in saved_config
    win._set_auto_save(False)
    assert not win._auto_save_action.isChecked()
    win.close()
