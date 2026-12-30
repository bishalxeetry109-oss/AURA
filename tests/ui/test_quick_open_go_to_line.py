"""Quick Open (:line) jumps the active editor to that line."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def _window(tmp_path: Path):
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def _dialog(win, tmp_path: Path):
    from aura.ui.widgets.command_palette import QuickOpenDialog

    dlg = QuickOpenDialog(
        str(tmp_path),
        win,
        active_file_provider=win._quick_active_file_name,
    )
    dlg.line_selected = win._quick_go_to_line
    return dlg


def test_colon_query_shows_go_to_line_row_and_jumps(qapp, tmp_path: Path) -> None:
    target = tmp_path / "demo.py"
    target.write_text("a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    editor = win.editor_tabs.open_file(str(target))
    qapp.processEvents()

    dlg = _dialog(win, tmp_path)
    dlg.input.setText(":4")
    qapp.processEvents()
    assert dlg.list.count() == 1
    item = dlg.list.item(0)
    row = dlg.list.itemWidget(item)
    assert row.label.text() == "Go to Line 4"
    assert row.detail_label is not None
    assert row.detail_label.text() == "demo.py"

    dlg._on_item_activated(item)
    qapp.processEvents()
    assert editor.get_cursor_position()["line"] == 4
    dlg.deleteLater()

    win.editor_tabs.close_all(force=True)
    win.close()


def test_colon_with_column_suffix_jumps_to_column(qapp, tmp_path: Path) -> None:
    target = tmp_path / "cols.py"
    target.write_text("alpha = 1\nbeta = 2\ngamma = 3\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    editor = win.editor_tabs.open_file(str(target))
    qapp.processEvents()

    dlg = _dialog(win, tmp_path)
    dlg.input.setText(":2:6")
    qapp.processEvents()
    assert dlg.list.count() == 1
    dlg._on_item_activated(dlg.list.item(0))
    qapp.processEvents()
    position = editor.get_cursor_position()
    assert position["line"] == 2
    assert position["column"] == 6
    dlg.deleteLater()

    win.editor_tabs.close_all(force=True)
    win.close()


def test_non_numeric_colon_is_not_a_line_query(qapp, tmp_path: Path) -> None:
    target = tmp_path / "notes.py"
    target.write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()

    dlg = _dialog(win, tmp_path)
    dlg.input.setText(":abc")
    qapp.processEvents()
    labels = [
        dlg.list.itemWidget(dlg.list.item(i)).label.text()
        for i in range(dlg.list.count())
        if dlg.list.itemWidget(dlg.list.item(i)) is not None
    ]
    assert not any(label.startswith("Go to Line") for label in labels)
    dlg.deleteLater()

    win.editor_tabs.close_all(force=True)
    win.close()
