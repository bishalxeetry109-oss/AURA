"""Reduce motion is honoured by widgets that animate without a config handle."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui import motion
from aura.ui.widgets.theme_picker import ThemeSwatch


def test_global_motion_flag_controls_no_arg_callers() -> None:
    try:
        motion.set_global_motion(True)
        assert motion.global_motion_enabled() is False
        assert motion.motion_allowed() is False
        motion.set_global_motion(False)
        assert motion.global_motion_enabled() is True
        assert motion.motion_allowed() is True
    finally:
        motion.set_global_motion(False)


def test_swatch_hover_snaps_when_motion_is_reduced(qapp) -> None:
    swatch = ThemeSwatch("dark", "Dark")
    try:
        motion.set_global_motion(True)
        swatch._animate_hover(1.0)
        assert swatch._hover == 1.0
        swatch._animate_hover(0.0)
        assert swatch._hover == 0.0
    finally:
        motion.set_global_motion(False)
        swatch.close()


def test_empty_state_emblem_stops_when_motion_is_reduced(qapp) -> None:
    from aura.ui.widgets.depth_empty import DepthEmblem

    emblem = DepthEmblem("info", size=48)
    try:
        emblem.set_animated(True)
        emblem.show()
        qapp.processEvents()
        motion.set_global_motion(True)
        emblem._tick()
        assert emblem._phase == 0.0
        assert not emblem._timer.isActive()
    finally:
        motion.set_global_motion(False)
        emblem.close()
