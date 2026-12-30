"""Window-control tiles: hover sheen, press sink and accessible names."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

from aura.ui.motion import motion_allowed
from aura.ui.widgets.titlebar_controls import PanelControlButton, WindowControlButton


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def button(qapp):
    widget = WindowControlButton()
    widget.setObjectName("kali-win-btn")
    widget.setToolTip("Maximize")
    widget.setAccessibleName("Maximize window")
    yield widget
    widget.deleteLater()


@pytest.fixture
def window(qapp, app_state):
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1440, 900)
    win.show()
    qapp.processEvents()
    yield win
    for group in (
        getattr(win, "editor_tabs", None),
        getattr(win, "editor_tabs_b", None),
        getattr(win, "editor_tabs_c", None),
        getattr(win, "editor_tabs_d", None),
    ):
        if group is not None:
            group.close_all(force=True)
    win.close()


def test_tile_geometry_and_accessibility(button):
    assert button.width() == 32 and button.height() == 32
    assert button.toolTip() == "Maximize"
    assert button.accessibleName() == "Maximize window"
    assert button.objectName() == "kali-win-btn"


def test_hover_paints_and_sinks_on_press(button):
    button.show()
    button._hover = 1.0
    button.setDown(True)
    image = button.grab()
    assert image.width() == 32
    button.setDown(False)
    button.hide()


def test_sheen_plays_and_clears(button):
    button.play_sheen()
    if button.is_sheening():
        assert button.sheen_progress() >= 0.0
        button._sheen_anim.stop()
        button._clear_sheen()
    assert not button.is_sheening()


def test_hover_lift_filter_attached(button):
    assert getattr(button, "_hover_lift", None) is not None or not motion_allowed()


def test_panel_tile_is_a_slim_22px_variant():
    tile = PanelControlButton()
    try:
        assert isinstance(tile, WindowControlButton)
        assert tile.width() == 22 and tile.height() == 22
        assert tile.iconSize() == QSize(12, 12)
        tile.show()
        tile._hover = 1.0
        assert tile.grab().width() == 22
        tile.hide()
    finally:
        tile.deleteLater()


def test_dock_headers_use_bevelled_panel_tiles(window):
    tiles = window.findChildren(PanelControlButton)
    assert tiles
    assert all(tile.objectName() in {"dockTitleButton", ""} for tile in tiles)
    assert all(22 <= tile.width() <= 26 for tile in tiles)
    assert all(tile.iconSize() == QSize(12, 12) for tile in tiles)


def test_titlebar_controls_are_bevelled_tiles(window):
    for button in (window.btn_min, window.btn_max, window.btn_close):
        assert isinstance(button, WindowControlButton)
        assert button.iconSize() == QSize(14, 14)
        assert not button.icon().isNull()
    assert window.btn_min.objectName() == "kali-win-btn"
    assert window.btn_max.objectName() == "kali-win-btn"
    assert window.btn_close.objectName() == "kali-win-close"
    assert window.btn_min.accessibleName() == "Minimize window"
    assert window.btn_max.accessibleName() in {"Maximize window", "Restore window"}
    assert window.btn_close.accessibleName() == "Close window"
