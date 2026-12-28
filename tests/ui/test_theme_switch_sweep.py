"""Live theme-switch sweep across every built-in theme."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_theme_switch_sweep_renders_and_retints(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.theme.palettes import THEMES
    from aura.ui.theme.tokens import resolve_theme, tokens_for

    win = MainWindow(app_state)
    win.resize(1200, 760)
    win.show()
    qapp.processEvents()
    for name in THEMES:
        win.set_theme(name)
        qapp.processEvents()
        assert win._theme_name == resolve_theme(name)
        assert not win.grab().toImage().isNull()
    win.set_theme("light")
    qapp.processEvents()
    hero = win.chat_panel.empty_hero
    assert hero._tokens["bg"] == tokens_for("light")["bg"]
    win.close()
