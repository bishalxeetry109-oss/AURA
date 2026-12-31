"""VS Code indentation shortcuts (Ctrl+] / Ctrl+[) on the Selection menu."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_indent_outdent_shortcuts(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    source = tmp_path / "sample.py"
    source.write_text("x = 1\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    editor = win.editor_tabs.open_file(str(source))
    qapp.processEvents()

    actions = {}
    for menu_action in win.menuBar().actions():
        menu = menu_action.menu()
        if menu is None:
            continue
        for action in menu.actions():
            if action.text() in ("Indent Line", "Outdent Line"):
                actions[action.text()] = action
    assert actions["Indent Line"].shortcut().toString() == "Ctrl+]"
    assert actions["Outdent Line"].shortcut().toString() == "Ctrl+["

    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    editor.editor.setTextCursor(cursor)
    actions["Indent Line"].trigger()
    qapp.processEvents()
    assert editor.text().startswith(("    x = 1", "\tx = 1"))
    actions["Outdent Line"].trigger()
    qapp.processEvents()
    assert editor.text().startswith("x = 1")

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
