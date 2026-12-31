"""Activity bar placement: left / right / hidden."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.qt import Qt


def test_activity_bar_position_defaults_to_left() -> None:
    cfg = AppConfig()
    assert cfg.sidebar.activity_bar_position == "left"


def test_activity_bar_moves_hides_and_restores(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()

    assert win.toolBarArea(win.nav_rail) == Qt.ToolBarArea.LeftToolBarArea
    assert win.nav_rail.isVisible()

    win._set_activity_bar_position("right")
    qapp.processEvents()
    assert win.toolBarArea(win.nav_rail) == Qt.ToolBarArea.RightToolBarArea
    assert win.nav_rail.isVisible()
    assert app_state.config_service.config.sidebar.activity_bar_position == "right"
    assert win._activity_bar_position_group.checkedAction().data() == "right"

    win._set_activity_bar_position("hidden")
    qapp.processEvents()
    assert not win.nav_rail.isVisible()
    assert app_state.config_service.config.sidebar.activity_bar_position == "hidden"

    win._set_activity_bar_position("left")
    qapp.processEvents()
    assert win.toolBarArea(win.nav_rail) == Qt.ToolBarArea.LeftToolBarArea
    assert win.nav_rail.isVisible()
    assert win._activity_bar_position_group.checkedAction().data() == "left"
    win.close()
