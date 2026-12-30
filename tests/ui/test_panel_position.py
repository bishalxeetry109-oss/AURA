"""Panel position: bottom / right / top."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.qt import Qt


def test_panel_position_default_is_bottom() -> None:
    assert AppConfig().sidebar.panel_position == "bottom"


def test_panel_position_moves_to_right_top_and_bottom(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    dock = win.terminal_dock
    assert win.dockWidgetArea(dock) == Qt.DockWidgetArea.BottomDockWidgetArea

    win._set_panel_position("right")
    qapp.processEvents()
    assert win.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
    assert dock.property("side") == "right"
    assert app_state.config_service.config.sidebar.panel_position == "right"
    assert win._panel_position_group.checkedAction().data() == "right"

    win._set_panel_position("top")
    qapp.processEvents()
    assert win.dockWidgetArea(dock) == Qt.DockWidgetArea.TopDockWidgetArea
    assert dock.property("side") == "top"
    assert app_state.config_service.config.sidebar.panel_position == "top"
    assert win._panel_position_group.checkedAction().data() == "top"

    win._set_panel_position("bottom")
    qapp.processEvents()
    assert win.dockWidgetArea(dock) == Qt.DockWidgetArea.BottomDockWidgetArea
    assert dock.property("side") == "bottom"
    win.close()
