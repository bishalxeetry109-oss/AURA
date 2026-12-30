"""Shared sheen cadence and focus-aware section-header sheen."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import (
    QApplication,
    QDockWidget,
    QEvent,
    QLineEdit,
    QMainWindow,
    Qt,
)
from aura.ui.widgets.primitives import SHEEN_DURATION_MS, SHEEN_EASING, SectionHeader


def _two_dock_window(qapp):
    win = QMainWindow()
    win.resize(720, 420)
    left = QDockWidget("Left", win)
    header = SectionHeader("Explorer")
    left.setWidget(header)
    right = QDockWidget("Right", win)
    edit = QLineEdit()
    right.setWidget(edit)
    win.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, left)
    win.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, right)
    win.show()
    win.activateWindow()
    qapp.processEvents()
    return win, header, edit


def test_section_header_sheen_fades_when_another_panel_holds_focus(qapp) -> None:
    win, header, edit = _two_dock_window(qapp)
    try:
        edit.setFocus()
        qapp.processEvents()
        assert header.sheen_gain_for_panel() == pytest.approx(0.35)
        header.parentWidget().setFocus()
        qapp.processEvents()
        assert header.sheen_gain_for_panel() == 1.0
    finally:
        win.close()


def test_section_header_paints_quieter_sheen_when_unfocused(qapp) -> None:
    header = SectionHeader("Explorer")
    header.resize(240, 34)
    header.show()
    qapp.processEvents()
    try:
        header._sheen = 0.5
        header._sheen_gain = 1.0
        focused = header.grab().toImage()
        header._sheen_gain = 0.35
        unfocused = header.grab().toImage()
        assert focused != unfocused
    finally:
        header.close()


def test_enter_event_stores_the_panel_gain(qapp) -> None:
    win, header, edit = _two_dock_window(qapp)
    try:
        edit.setFocus()
        qapp.processEvents()
        QApplication.sendEvent(header, QEvent(QEvent.Type.Enter))
        assert header.sheen_gain() == pytest.approx(0.35)
    finally:
        win.close()


def test_status_chips_share_the_section_header_sheen_cadence(qapp) -> None:
    from aura.ui.widgets.main_window_status import _StatusChipLabel, _StatusSheenButton

    button = _StatusSheenButton()
    label = _StatusChipLabel("0 tok")
    try:
        for chip in (button, label):
            assert chip._sheen_anim.duration() == SHEEN_DURATION_MS
            assert chip._sheen_anim.easingCurve().type() == SHEEN_EASING
    finally:
        button.close()
        label.close()
