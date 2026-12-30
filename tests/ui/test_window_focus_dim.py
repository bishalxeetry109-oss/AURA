"""The window dims the ambient room smoothly while at rest (inactive)."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_window_activity_animates_and_dims_the_room(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    try:
        win._motion_ok = True
        win._inactive_level_value = 0.0
        win._set_window_activity(False)
        anim = getattr(win, "_inactive_anim", None)
        assert anim is not None
        assert anim.state().name == "Running"
        anim.stop()
        win._on_inactive_level(1.0)
        assert win._inactive_level() == pytest.approx(1.0)
        win.update()
        qapp.processEvents()
        dim = win.grab().toImage()
        assert not dim.isNull()

        win._on_inactive_level(0.0)
        win.update()
        qapp.processEvents()
        lit = win.grab().toImage()
        assert lit != dim
    finally:
        win.close()


def test_reduced_motion_switches_window_dim_instantly(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    try:
        win._motion_ok = False
        win._set_window_activity(False)
        assert win._inactive_level() == pytest.approx(1.0)
        assert win._window_active is False
        win._set_window_activity(True)
        assert win._inactive_level() == pytest.approx(0.0)
        assert win._window_active is True
    finally:
        win.close()
