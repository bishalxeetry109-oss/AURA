"""Splash handoff: the orbit ring blooms outward as the card dissolves."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.splash import HANDOFF_MS, SplashScreen


def test_splash_dismiss_starts_the_handoff(qapp) -> None:
    splash = SplashScreen(theme="aurora", animated=True)
    try:
        splash.show()
        qapp.processEvents()
        splash.dismiss()
        assert splash._dismissing is True
        assert splash._fade is not None
        assert splash._fade.duration() == HANDOFF_MS
        splash._fade.stop()
    finally:
        splash.close()


def test_handoff_frames_bloom_the_orbit_ring(qapp) -> None:
    splash = SplashScreen(theme="aurora", animated=True)
    try:
        splash.show()
        qapp.processEvents()
        splash._timer.stop()
        splash._handoff = 0.0
        splash.update()
        qapp.processEvents()
        rest = splash.grab().toImage()
        splash._handoff = 0.5
        splash.update()
        qapp.processEvents()
        blooming = splash.grab().toImage()
        assert rest != blooming
        assert splash.handoff_progress() == 0.5
    finally:
        splash.close()


def test_reduced_motion_dismiss_skips_the_handoff(qapp) -> None:
    splash = SplashScreen(theme="aurora", animated=False)
    try:
        splash.show()
        qapp.processEvents()
        splash.dismiss()
        assert splash._dismissing is True
        assert splash._fade is None
        assert splash.handoff_progress() == 0.0
    finally:
        splash.close()
