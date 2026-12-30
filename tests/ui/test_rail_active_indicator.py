"""Activity-rail sliding indicator: tracks the active rail tile."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolBar

from aura.ui.motion import motion_allowed
from aura.ui.widgets.sidebar_3d import RailActiveIndicator, RailButton3D


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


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


def _rail_with_buttons(qapp):
    rail = QToolBar()
    rail.setOrientation(Qt.Orientation.Vertical)
    rail.setFixedSize(42, 140)
    buttons = []
    for _ in range(3):
        btn = RailButton3D()
        btn.setCheckable(True)
        btn.setFixedSize(32, 32)
        rail.addWidget(btn)
        buttons.append(btn)
    rail.show()
    qapp.processEvents()
    return rail, buttons


def test_indicator_tracks_button_geometry(qapp):
    rail, buttons = _rail_with_buttons(qapp)
    indicator = RailActiveIndicator(rail)
    indicator.track(buttons[0], animate=False)
    assert indicator.button() is buttons[0]
    assert indicator.isVisible()
    origin = buttons[0].mapTo(rail, buttons[0].rect().topLeft())
    assert indicator.pos() == origin
    rail.deleteLater()


def test_indicator_slides_to_the_next_tile(qapp):
    rail, buttons = _rail_with_buttons(qapp)
    indicator = RailActiveIndicator(rail)
    indicator.track(buttons[0], animate=False)
    indicator.track(buttons[2])
    if motion_allowed():
        assert indicator.is_sliding()
    QTest.qWait(320)
    target = buttons[2].mapTo(rail, buttons[2].rect().topLeft())
    assert indicator.pos() == target
    assert indicator.button() is buttons[2]
    rail.deleteLater()


def test_indicator_hides_when_no_active_button(qapp):
    rail, buttons = _rail_with_buttons(qapp)
    indicator = RailActiveIndicator(rail)
    indicator.track(buttons[0], animate=False)
    indicator.track(None)
    assert indicator.button() is None
    assert not indicator.isVisible()
    rail.deleteLater()


def test_window_rail_owns_a_sliding_indicator(window, qapp):
    indicator = window._rail_indicator
    assert isinstance(indicator, RailActiveIndicator)
    assert indicator.button() is not None
    for btn in window.nav_rail.findChildren(RailButton3D):
        assert btn._show_active_bar is False
    window._select_workspace("models")
    qapp.processEvents()
    assert indicator.button() is window._rail_buttons["models"]
    QTest.qWait(260)
    target = window._rail_buttons["models"].mapTo(
        window.nav_rail, window._rail_buttons["models"].rect().topLeft()
    )
    assert indicator.pos() == target
