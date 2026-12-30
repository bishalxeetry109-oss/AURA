"""Zen mode depth curtain: snapshot dissolves over the new layout."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QWidget
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.zen_curtain import ZenCurtain


def test_zen_curtain_paints_and_fades(qapp) -> None:
    host = QWidget()
    host.setStyleSheet("background: #101226;")
    host.resize(480, 300)
    host.show()
    qapp.processEvents()
    curtain = ZenCurtain(host, host.grab(), tokens_for("aurora"), 200)
    curtain.start()
    qapp.processEvents()
    try:
        assert curtain.is_active()
        curtain.set_progress(0.0)
        start = curtain.grab().toImage()
        curtain.set_progress(0.5)
        middle = curtain.grab().toImage()
        curtain.set_progress(1.0)
        end = curtain.grab().toImage()
        assert not start.isNull()
        assert middle != start
        assert end != middle
        curtain._finish()
        assert not curtain.is_active()
    finally:
        host.close()


def test_zen_mode_toggle_plays_the_depth_curtain(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win._toggle_zen_mode()
    qapp.processEvents()
    assert win._zen_mode
    curtains = win.findChildren(ZenCurtain)
    assert curtains
    for item in curtains:
        item.animation().stop()
        item._finish()

    win._toggle_zen_mode()
    qapp.processEvents()
    assert not win._zen_mode
    curtains = win.findChildren(ZenCurtain)
    assert curtains
    for item in curtains:
        item.animation().stop()
        item._finish()
    win.close()


def test_reduced_motion_skips_the_zen_curtain(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win._motion_ok = False
    win._toggle_zen_mode()
    qapp.processEvents()
    assert win._zen_mode
    assert not win.findChildren(ZenCurtain)
    win._toggle_zen_mode()
    win.close()
