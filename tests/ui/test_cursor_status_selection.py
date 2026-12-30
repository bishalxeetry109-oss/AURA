"""Status bar cursor position shows the selection length like VS Code."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_cursor_status_shows_selected_count(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.qt import QTextCursor

    source = tmp_path / "sample.py"
    source.write_text("hello world\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    editor = win.editor_tabs.open_file(str(source))
    qapp.processEvents()

    win._update_cursor_status(1, 1)
    assert win.cursor_label.text() == "Ln 1, Col 1"

    widget = editor.editor
    cursor = widget.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    widget.setTextCursor(cursor)
    win._update_cursor_status(1, 6)
    assert win.cursor_label.text() == "Ln 1, Col 6 (5 selected)"

    cursor.clearSelection()
    widget.setTextCursor(cursor)
    win._update_cursor_status(1, 1)
    assert win.cursor_label.text() == "Ln 1, Col 1"

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
