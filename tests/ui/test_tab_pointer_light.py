"""The editor tab strip catches the shared pointer light."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QPoint, QTabBar
from aura.ui.theme.palettes import AURORA
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.living_chrome import ChromePointerLight, paint_pointer_glow


def test_paint_pointer_glow_reports_and_draws(qapp) -> None:
    from aura.ui.qt import QImage, QPainter, QRect

    image = QImage(300, 34, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    assert paint_pointer_glow(painter, QRect(0, 0, 300, 34), 150.0, AURORA) is True
    assert paint_pointer_glow(painter, QRect(0, 0, 300, 34), 150.0, AURORA, intensity=0.0) is False
    painter.end()
    assert sum(1 for x in range(0, 300, 10) if image.pixelColor(x, 17).alpha() > 0) > 5


def test_tab_bar_light_tracks_pointer_and_fades(qapp) -> None:
    bar = QTabBar()
    bar.addTab("hello.py")
    bar.resize(420, 34)
    bar.show()
    light = ChromePointerLight(bar, AURORA)
    try:
        qapp.processEvents()
        inside = bar.mapToGlobal(QPoint(140, 17))
        for _ in range(12):
            light.tick_pointer(inside)
        x, alpha = light.pointer_state()
        assert alpha > 0.5
        assert abs(x - 140.0) < 24.0

        outside = bar.mapToGlobal(QPoint(2000, 600))
        for _ in range(40):
            light.tick_pointer(outside)
        _x, faded = light.pointer_state()
        assert faded < 0.05
    finally:
        bar.close()


def test_tab_bar_light_freezes_when_motion_is_off(qapp) -> None:
    bar = QTabBar()
    bar.addTab("hello.py")
    bar.resize(420, 34)
    bar.show()
    light = ChromePointerLight(bar, AURORA)
    try:
        light.set_animated(False)
        light.tick_pointer(bar.mapToGlobal(QPoint(140, 17)))
        assert light.pointer_state() == (0.0, 0.0)
    finally:
        bar.close()


def test_editor_tabs_mount_a_pointer_light_on_the_tab_bar(qapp) -> None:
    tabs = EditorTabs()
    try:
        light = tabs.tabBar().findChild(ChromePointerLight)
        assert light is not None
        assert light.parent() is tabs.tabBar()
    finally:
        tabs.close()
