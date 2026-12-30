"""Change Language Mode palette command and Ctrl+K M shortcut."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_language_mode_command_wiring(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    assert win._language_shortcut.key().toString() == "Ctrl+K, M"

    opened: list[str] = []
    win._show_language_menu = lambda: opened.append("menu")
    palette = win._build_command_palette()
    by_id = {cid: cb for cid, _label, cb, _icon in palette._commands}
    assert "change_language_mode" in by_id
    by_id["change_language_mode"]()
    qapp.processEvents()
    assert opened == ["menu"]
    win.close()
