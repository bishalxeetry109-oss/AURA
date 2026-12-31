"""F1 opens the command palette like Ctrl+Shift+P."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_command_palette_has_f1_shortcut(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    action = None
    for menu_action in win.menuBar().actions():
        menu = menu_action.menu()
        if menu is None:
            continue
        for item in menu.actions():
            if item.text() == "Command Palette...":
                action = item
    assert action is not None
    keys = [seq.toString() for seq in action.shortcuts()]
    assert "Ctrl+Shift+P" in keys and "F1" in keys
    win.close()
