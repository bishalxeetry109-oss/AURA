"""3D splash screen rendering, motion and dismissal."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.splash import SplashScreen


def test_splash_renders_and_animates(qapp) -> None:
    splash = SplashScreen(theme="aurora", animated=True)
    splash.show()
    qapp.processEvents()
    assert splash._timer.isActive()
    splash._phase = 0.0
    splash.update()
    qapp.processEvents()
    first = splash.grab().toImage()
    splash._phase = 1.4
    splash.update()
    qapp.processEvents()
    second = splash.grab().toImage()
    assert not first.isNull() and not second.isNull()
    assert first != second
    splash.dismiss()
    assert splash._dismissing is True
    if splash._fade is not None:
        splash._fade.stop()
    splash.close()


def test_reveal_shell_crossfades_main_window(qapp) -> None:
    import time

    from aura.app import reveal_shell
    from aura.ui.qt import QWidget

    window = QWidget()
    window.resize(220, 140)
    splash = SplashScreen(theme="aurora", animated=True)
    reveal_shell(window, splash, animated=True)
    assert window.windowOpacity() < 0.05
    deadline = time.time() + 1.5
    while time.time() < deadline and window.windowOpacity() < 0.995:
        qapp.processEvents()
        time.sleep(0.01)
    assert window.windowOpacity() == pytest.approx(1.0, abs=0.02)
    if splash._fade is not None:
        splash._fade.stop()
    splash.close()
    window.close()

    still = QWidget()
    reveal_shell(still, None, animated=False)
    assert still.windowOpacity() == 1.0
    still.close()


def test_splash_static_under_reduced_motion(qapp) -> None:
    splash = SplashScreen(theme="light", animated=False, depth_scale=0.55)
    assert splash._depth_scale == 0.55
    splash.show()
    qapp.processEvents()
    assert splash._timer.isActive() is False
    image = splash.grab().toImage()
    assert not image.isNull()
    splash.dismiss()
    assert splash.isVisible() is False
