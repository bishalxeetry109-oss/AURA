"""Edit → Replace in Files (Ctrl+Shift+H) opens search with replace visible."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QTextCursor


def test_replace_in_files_shows_replace_row(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    source = tmp_path / "sample.py"
    source.write_text("alpha beta\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    editor = win.editor_tabs.open_file(str(source))
    qapp.processEvents()
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)

    win.search_panel.replace_toggle.setChecked(False)
    win._replace_in_files()
    qapp.processEvents()
    assert win.explorer_panel.current_tab() == "search"
    assert win.search_panel.replace_toggle.isChecked() is True
    assert not win.search_panel.replace_row.isHidden()
    assert win.search_panel.query_edit.text() == "alpha"

    palette = win._build_command_palette()
    ids = {cid for cid, _label, _cb, _icon in palette._commands}
    assert "replace_in_files" in ids

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
