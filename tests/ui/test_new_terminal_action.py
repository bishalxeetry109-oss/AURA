"""Terminal: New Terminal always adds a tab instead of toggling the panel."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_new_terminal_creates_tab_and_reveals_panel(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    before = win.terminal.tabs.count()
    win._new_terminal()
    qapp.processEvents()
    assert win.terminal.tabs.count() == before + 1
    assert win.terminal_dock.isVisible()
    win._new_terminal()
    qapp.processEvents()
    assert win.terminal.tabs.count() == before + 2
    win.close()
