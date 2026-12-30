"""Palette `View: Terminal` reveals the terminal panel tab."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_show_terminal_command_reveals_panel(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.terminal_dock.setVisible(False)
    qapp.processEvents()

    palette = win._build_command_palette()
    callback = None
    for command_id, label, cb, _icon in palette._commands:
        if command_id == "show_terminal":
            callback = cb
            assert label == "View: Terminal"
    assert callback is not None
    callback()
    qapp.processEvents()
    assert win.terminal_dock.isVisible()
    assert win._panel_tabs.tabText(win._panel_tabs.currentIndex()) == "Terminal"
    win.close()
