"""The editor-toolbar beacon breathes and the window controls read as keycaps."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.editor_toolbar import EditorToolbar, _Beacon


def test_beacon_paints_changing_frames_when_animated(qapp) -> None:
    beacon = _Beacon()
    try:
        beacon.show()
        beacon.set_animated(True)
        beacon.set_phase(0.0)
        first = beacon.grab().toImage()
        beacon.set_phase(1.4)
        second = beacon.grab().toImage()
        assert not first.isNull()
        assert first != second
    finally:
        beacon.close()


def test_beacon_freezes_with_motion_off(qapp) -> None:
    beacon = _Beacon()
    try:
        beacon.set_animated(False)
        assert not beacon.is_animating()
        beacon.set_phase(0.0)
        first = beacon.grab().toImage()
        beacon.set_phase(1.4)
        second = beacon.grab().toImage()
        assert first == second
    finally:
        beacon.close()


def test_toolbar_forwards_motion_state_to_the_beacon(qapp) -> None:
    toolbar = EditorToolbar()
    try:
        toolbar.show()
        toolbar.set_motion_enabled(False)
        assert not toolbar.beacon().is_animating()
        toolbar.set_motion_enabled(True)
        assert toolbar.beacon().is_animating()
    finally:
        toolbar.close()


def test_window_controls_are_styled_as_keycaps() -> None:
    qss = build_qss("aurora")
    assert "QToolButton#kali-win-btn:pressed" in qss
    assert "QToolButton#kali-win-close:hover" in qss
    block = qss.split("QToolButton#kali-win-btn, QToolButton#kali-win-close {", 1)[1][:320]
    assert "qlineargradient" in block


def test_main_window_themes_the_toolbar_beacon(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        win.show()
        qapp.processEvents()
        assert win.editor_toolbar.beacon().is_animating() == bool(win._motion_ok)
    finally:
        win.close()
