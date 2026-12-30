"""VS Code activity-view shortcuts and the Extensions rail target."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_activity_view_shortcuts_switch_tabs(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()

    sequences = [sc.key().toString() for sc in win._view_shortcuts]
    assert sequences == ["Ctrl+Shift+E", "Ctrl+Shift+G", "Ctrl+Shift+D", "Ctrl+Shift+X"]

    for shortcut, expected in zip(
        win._view_shortcuts, ("files", "git", "debug", "extensions"), strict=True
    ):
        win.explorer_panel.switch_tab("search")
        shortcut.activated.emit()
        qapp.processEvents()
        assert win.explorer_panel.current_tab() == expected

    win.explorer_panel.switch_tab("search")
    win._open_sidebar_view("extensions")
    qapp.processEvents()
    assert win.explorer_panel.current_tab() == "extensions"
    win.close()
