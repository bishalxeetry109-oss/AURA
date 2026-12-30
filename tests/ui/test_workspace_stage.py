"""Depth-push transitions for the full-page workspace stage."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QColor, QPixmap, QWidget
from aura.ui.theme.palettes import AURORA, LIGHT
from aura.ui.widgets.workspace_stage import DepthPageOverlay, WorkspaceStage


def _pixmap(color: str, width: int = 320, height: int = 200) -> QPixmap:
    pixmap = QPixmap(width, height)
    pixmap.fill(QColor(color))
    return pixmap


def _overlay_frame(progress: float, tokens: dict | None = None) -> object:
    overlay = DepthPageOverlay()
    overlay.resize(320, 200)
    overlay.set_tokens(tokens or AURORA)
    overlay.begin(_pixmap("#203050"), _pixmap("#d0a050"))
    overlay.set_progress(progress)
    image = overlay.grab().toImage()
    overlay.finish()
    overlay.close()
    return image


def test_overlay_animates_between_outgoing_and_incoming_planes(qapp) -> None:
    early = _overlay_frame(0.1)
    late = _overlay_frame(0.85)
    assert not early.isNull() and not late.isNull()
    assert early != late


def test_overlay_has_an_opaque_room_backdrop(qapp) -> None:
    image = _overlay_frame(0.45)
    corner = image.pixelColor(4, image.height() - 4)
    assert corner.alpha() == 255


def test_overlay_uses_theme_accent_for_the_light_pass(qapp) -> None:
    aurora = _overlay_frame(0.55, AURORA)
    light = _overlay_frame(0.55, LIGHT)
    assert aurora != light


def test_workspace_stage_skips_animation_when_motion_is_off(qapp) -> None:
    stage = WorkspaceStage()
    first = QWidget()
    second = QWidget()
    stage.addWidget(first)
    stage.addWidget(second)
    stage.resize(640, 400)
    stage.set_motion_enabled(False)
    stage.show()
    qapp.processEvents()
    try:
        stage.setCurrentWidget(second)
        qapp.processEvents()
        assert stage.currentWidget() is second
        assert stage.is_transitioning() is False
        assert stage.overlay().isHidden()
    finally:
        stage.close()


def test_workspace_stage_runs_depth_push_between_visible_pages(qapp) -> None:
    stage = WorkspaceStage()
    first = QWidget()
    second = QWidget()
    first.setStyleSheet("background:#22304c;")
    second.setStyleSheet("background:#c79a55;")
    stage.addWidget(first)
    stage.addWidget(second)
    stage.resize(640, 400)
    stage.show()
    qapp.processEvents()
    try:
        stage.setCurrentWidget(second)
        qapp.processEvents()
        assert stage.currentWidget() is second
        assert stage.is_transitioning() is True
        assert not stage.overlay().isHidden()
        stage.cancel_transition()
        assert stage.is_transitioning() is False
        assert stage.overlay().isHidden()
    finally:
        stage.close()


def test_main_window_hosts_the_workspace_stage(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        win.show()
        qapp.processEvents()
        assert isinstance(win.workspace_stack, WorkspaceStage)
        assert win.workspace_stack.motion_enabled() == bool(win._motion_ok)
        win._select_workspace("editor")
        assert win.workspace_stack.currentWidget() is win.editor_split_container
    finally:
        win.close()
