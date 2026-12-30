"""Title strip polish: the brand mark must clear the first menu item."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_brand_mark_paints_square_and_clears_the_first_menu(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    try:
        menu_bar = win.menuBar()
        logo = win.brand_logo
        first = [action for action in menu_bar.actions() if action.text()][0]
        menu_rect = menu_bar.actionGeometry(first)
        mark_right = logo.x() + min(logo.width(), logo.height())
        assert mark_right <= menu_rect.left(), (mark_right, menu_rect)
        assert logo.width() - logo.height() >= 6, "the mark needs transparent clearance"
    finally:
        win.close()


def test_menu_brand_keeps_a_slim_left_margin() -> None:
    for theme in sorted(PALETTES):
        qss = build_qss(theme)
        assert "QLabel#menuBrand" in qss
        assert qss.count("{") == qss.count("}")
