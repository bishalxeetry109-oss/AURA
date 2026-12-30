"""Tests for the dock exit choreography (slide + scale ghost)."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QColor, QPixmap, QPoint, QWidget
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.dock_motion import DockExitGhost


def _pixmap(width: int = 80, height: int = 140) -> QPixmap:
    pixmap = QPixmap(width, height)
    pixmap.fill(QColor("#3a56c8"))
    return pixmap


def test_ghost_slides_scales_and_fades(qapp) -> None:
    host = QWidget()
    host.resize(320, 320)
    host.show()
    qapp.processEvents()
    ghost = DockExitGhost(host, _pixmap(), QPoint(0, 0), "left", tokens_for("aurora"), 160)
    ghost.start()
    qapp.processEvents()
    assert ghost.is_active()
    assert ghost.side() == "left"

    ghost.set_progress(0.0)
    start = ghost.grab().toImage()
    ghost.set_progress(0.5)
    middle = ghost.grab().toImage()
    ghost.set_progress(1.0)
    end = ghost.grab().toImage()
    assert not start.isNull()
    assert middle != start
    assert end != middle
    ghost._finish()
    assert not ghost.is_active()
    host.close()


def test_ghost_is_click_through_and_bounded(qapp) -> None:
    host = QWidget()
    ghost = DockExitGhost(host, _pixmap(), QPoint(10, 20), "right", tokens_for("aurora"))
    from aura.ui.qt import Qt

    assert ghost.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert ghost.geometry().width() == 80
    assert ghost.side() == "right"
    # Unknown side falls back to a valid direction.
    fallback = DockExitGhost(host, _pixmap(), QPoint(0, 0), "nope")
    assert fallback.side() == "left"
    host.close()


def test_main_window_choreographs_dock_close(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    assert win.explorer_dock.isVisible()

    win._toggle_explorer_dock()
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    ghosts = win.findChildren(DockExitGhost)
    assert ghosts, "closing the explorer dock should spawn an exit ghost"
    ghost = ghosts[-1]
    assert ghost.side() == "left"
    assert ghost is win._dock_exit_ghost
    ghost.animation().stop()
    ghost._finish()

    win._toggle_chat_dock()
    qapp.processEvents()
    assert not win.chat_dock.isVisible()
    chat_ghosts = [g for g in win.findChildren(DockExitGhost) if g.side() == "right"]
    assert chat_ghosts
    for item in win.findChildren(DockExitGhost):
        item.animation().stop()
        item._finish()
    win.close()


def test_reduced_motion_skips_dock_exit_ghost(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win._motion_ok = False
    win._toggle_explorer_dock()
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    assert not win.findChildren(DockExitGhost)
    win.close()


def test_enter_settle_scales_into_place(qapp) -> None:
    from aura.ui.widgets.dock_motion import DockEnterSettle

    host = QWidget()
    host.setStyleSheet("background: #202440;")
    host.resize(180, 260)
    host.show()
    qapp.processEvents()
    settle = DockEnterSettle(host, "left", tokens_for("aurora"), 140)
    settle.start()
    qapp.processEvents()
    try:
        assert settle.is_active()
        assert settle.side() == "left"
        settle.set_progress(0.0)
        start = settle.grab().toImage()
        settle.set_progress(0.5)
        middle = settle.grab().toImage()
        settle.set_progress(1.0)
        end = settle.grab().toImage()
        assert not start.isNull()
        assert middle != start
        assert end != middle
        settle._finish()
        assert not settle.is_active()
    finally:
        host.close()


def test_main_window_settles_a_reopened_dock(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets.dock_motion import DockEnterSettle

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win._toggle_explorer_dock()
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    win._toggle_explorer_dock()
    qapp.processEvents()
    assert win.explorer_dock.isVisible()
    win._finish_dock_reveal(win.explorer_dock, 220)
    qapp.processEvents()
    settles = win.explorer_dock.findChildren(DockEnterSettle)
    assert settles
    assert settles[-1].side() == "left"
    for item in settles:
        item.animation().stop()
        item._finish()
    qapp.processEvents()

    before = len(win.explorer_dock.findChildren(DockEnterSettle))
    win._motion_ok = False
    win._dock_enter_settle(win.explorer_dock)
    qapp.processEvents()
    assert len(win.explorer_dock.findChildren(DockEnterSettle)) == before
    win.close()


def test_panel_maximize_ghosts_side_docks_and_settles_on_restore(
    qapp, app_state
) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets.dock_motion import DockEnterSettle

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win._toggle_panel_maximize()
    qapp.processEvents()
    assert win._panel_maximized
    assert not win.explorer_dock.isVisible()
    assert not win.chat_dock.isVisible()
    sides = {ghost.side() for ghost in win.findChildren(DockExitGhost)}
    assert "left" in sides and "right" in sides

    win._toggle_panel_maximize()
    qapp.processEvents()
    assert not win._panel_maximized
    assert win.explorer_dock.isVisible()
    settles = win.findChildren(DockEnterSettle)
    assert settles
    for item in win.findChildren(DockEnterSettle):
        item.animation().stop()
        item._finish()
    for ghost in win.findChildren(DockExitGhost):
        ghost.animation().stop()
        ghost._finish()
    win.close()
