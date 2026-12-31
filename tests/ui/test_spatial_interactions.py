"""Spatial interaction pass: palette depth stage and tab lift echo."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QPoint, QWidget
from aura.ui.widgets.command_palette import CommandPalette
from aura.ui.widgets.editor_tabs import EditorTabs, _DepthTabBar


def test_command_palette_draws_animated_depth_stage(qapp) -> None:
    host = QWidget()
    host.resize(1000, 700)
    host.show()
    qapp.processEvents()
    palette = CommandPalette(host)
    palette.add_command("new", "File: New File", lambda: None, "new_file")
    palette.add_command("zen", "View: Toggle Zen Mode", lambda: None, "expand")
    palette.show()
    qapp.processEvents()
    appear = getattr(palette, "_appear_anim", None)
    if appear is not None:
        appear.stop()
    palette._depth_anim.stop()

    palette._depth_progress = 0.05
    palette.update()
    qapp.processEvents()
    opening = palette.grab().toImage()
    palette._depth_progress = 1.0
    palette.update()
    qapp.processEvents()
    settled = palette.grab().toImage()

    margins = palette.layout().contentsMargins()
    assert margins.left() == 30 and margins.bottom() == 46
    assert not opening.isNull() and not settled.isNull()
    assert opening != settled
    assert palette._depth_anim.duration() > 0
    palette.close()
    host.close()


def test_depth_tab_bar_paints_lift_echo_and_respects_motion(qapp) -> None:
    bar = _DepthTabBar()
    bar.addTab("a.py")
    bar.addTab("b.py")
    bar.resize(300, 36)
    bar.show()
    bar.setCurrentIndex(1)
    qapp.processEvents()
    bar._lift_anim.stop()
    bar._lift = 0.1
    bar.update()
    qapp.processEvents()
    lifting = bar.grab().toImage()
    bar._lift = 1.0
    bar.update()
    qapp.processEvents()
    resting = bar.grab().toImage()
    assert lifting != resting
    bar.trigger_lift()
    assert bar._lift_anim.duration() == 230
    bar.set_motion_enabled(False)
    bar.trigger_lift()
    assert bar._lift == 1.0
    bar.close()


def test_editor_groups_use_depth_tab_bar(qapp) -> None:
    tabs = EditorTabs()
    assert isinstance(tabs.tabBar(), _DepthTabBar)
    tabs.set_motion_enabled(False)
    assert tabs.tabBar()._motion_enabled is False
    tabs.set_motion_enabled(True)
    assert tabs.tabBar()._motion_enabled is True
    tabs.close()


def test_editor_group_rim_pulses_on_transfer(qapp) -> None:
    tabs = EditorTabs()
    tabs.resize(620, 320)
    tabs.show()
    qapp.processEvents()
    rim = tabs._depth_rim
    rim._anim.stop()
    tabs.replay_tab_lift()
    assert not rim.isHidden()
    rim._anim.stop()
    rim._level = 1.0
    rim.update()
    qapp.processEvents()
    lit = rim.grab().toImage()
    rim._level = 0.0
    rim.update()
    qapp.processEvents()
    resting = rim.grab().toImage()
    assert lit != resting
    tabs.set_zen_focus(True)
    assert not rim.isHidden()
    assert rim._rest_level == 0.46
    tabs.set_zen_focus(False, dim=True)
    assert rim.isHidden()
    assert rim._rest_level == 0.0
    assert not tabs._focus_scrim.isHidden()
    assert tabs._focus_scrim._dim == 0.24
    tabs.set_zen_focus(False, dim=False)
    assert tabs._focus_scrim.isHidden()
    tabs.close()


def test_drag_ghost_renders_and_dissolves(qapp) -> None:
    tabs = EditorTabs()
    tabs.addTab(QWidget(), "example.py")
    tabs.resize(720, 420)
    tabs.show()
    qapp.processEvents()
    ghost = tabs._drag_ghost
    assert ghost.isHidden()
    tabs._show_drag_ghost(0, "example.py")
    tabs._move_drag_ghost(120, 14)
    qapp.processEvents()
    assert not ghost.isHidden()
    ghost._fade.stop()
    ghost._opacity = 1.0
    ghost.update()
    qapp.processEvents()
    visible = ghost.grab().toImage()
    ghost._opacity = 0.0
    ghost.update()
    qapp.processEvents()
    faded = ghost.grab().toImage()
    assert visible != faded
    ghost._finish()
    assert ghost.isHidden()
    tabs.close()


def test_depth_tab_bar_paints_a_spatial_drop_rail(qapp) -> None:
    bar = _DepthTabBar()
    bar.setMovable(True)
    bar.addTab("a.py")
    bar.addTab("b.py")
    bar.addTab("c.py")
    bar.resize(360, 36)
    bar.show()
    qapp.processEvents()
    resting = bar.grab().toImage()
    bar._drag_active = True
    bar._drag_pos = QPoint(172, 14)
    bar.update()
    qapp.processEvents()
    dragging = bar.grab().toImage()
    assert dragging != resting
    bar._drag_active = False
    bar._drag_pos = None
    bar.set_motion_enabled(False)
    bar.update()
    qapp.processEvents()
    assert bar.grab().toImage() == resting
    bar.close()
