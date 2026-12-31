"""VS Code shortcuts for Output, Debug Console and Settings."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def _find_action(win, label: str):
    for menu_action in win.menuBar().actions():
        menu = menu_action.menu()
        if menu is None:
            continue
        for action in menu.actions():
            if action.text() == label:
                return action
    return None


def test_output_and_debug_console_shortcuts(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()

    output = _find_action(win, "Output")
    debug_console = _find_action(win, "Debug Console")
    settings = _find_action(win, "Settings...")
    assert output is not None and output.shortcut().toString() == "Ctrl+Shift+U"
    assert debug_console is not None and debug_console.shortcut().toString() == "Ctrl+Shift+Y"
    assert settings is not None and settings.shortcut().toString() == "Ctrl+,"

    output.trigger()
    qapp.processEvents()
    assert win._panel_tabs.tabText(win._panel_tabs.currentIndex()) == "Output"
    debug_console.trigger()
    qapp.processEvents()
    assert win._panel_tabs.tabText(win._panel_tabs.currentIndex()) == "Debug Console"
    win.close()


def test_palette_output_and_debug_console_commands(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    palette = win._build_command_palette()
    by_id = {cid: (label, cb) for cid, label, cb, _icon in palette._commands}
    assert by_id["output_panel"][0] == "View: Output"
    assert by_id["debug_console_panel"][0] == "View: Debug Console"
    by_id["output_panel"][1]()
    qapp.processEvents()
    assert win._panel_tabs.tabText(win._panel_tabs.currentIndex()) == "Output"
    by_id["debug_console_panel"][1]()
    qapp.processEvents()
    assert win._panel_tabs.tabText(win._panel_tabs.currentIndex()) == "Debug Console"
    win.close()
