"""Go → Go to Last Edit Location jumps back to recent edits."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

pytestmark = pytest.mark.serial_qt


def _window(tmp_path: Path):
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def _type_at_line(editor, line: int, text: str) -> None:
    cursor = editor.editor.textCursor()
    block = editor.editor.document().findBlockByNumber(line - 1)
    cursor.setPosition(block.position())
    editor.editor.setTextCursor(cursor)
    editor.editor.insertPlainText(text)


def test_go_to_last_edit_location_walks_back_through_edits(qapp, tmp_path: Path) -> None:
    target = tmp_path / "edits.py"
    target.write_text("a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    editor = win.editor_tabs.open_file(str(target))
    qapp.processEvents()

    _type_at_line(editor, 1, "# x\n")
    qapp.processEvents()
    _type_at_line(editor, 3, "# y\n")
    qapp.processEvents()
    editor.goto_line(6)
    qapp.processEvents()
    assert editor.get_cursor_position()["line"] == 6

    win._go_to_last_edit_location()
    qapp.processEvents()
    assert editor.get_cursor_position()["line"] == 4

    win._go_to_last_edit_location()
    qapp.processEvents()
    assert editor.get_cursor_position()["line"] == 2

    win.editor_tabs.close_all(force=True)
    win.close()


def test_go_to_last_edit_location_without_history_reports_status(qapp, tmp_path: Path) -> None:
    target = tmp_path / "empty.py"
    target.write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()

    assert win.editor_tabs.go_to_last_edit_location() is False
    win._go_to_last_edit_location()
    qapp.processEvents()
    assert "No previous edit location" in win.statusBar().currentMessage()

    win.editor_tabs.close_all(force=True)
    win.close()


def test_last_edit_location_has_menu_and_palette_command(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    menu_labels = [
        action.text()
        for menu_action in win.menuBar().actions()
        if menu_action.menu() is not None
        for action in menu_action.menu().actions()
    ]
    assert "Go to Last Edit Location" in menu_labels
    palette = win._build_command_palette()
    command_ids = [command[0] for command in palette._commands]
    assert "last_edit_location" in command_ids
    win.close()
