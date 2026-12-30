"""The send orb releases an expanding pulse ring on send."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import AURORA
from aura.ui.widgets.send_orb import DepthSendButton


def _orb() -> DepthSendButton:
    button = DepthSendButton(tokens=AURORA)
    button.resize(32, 32)
    button.show()
    return button


def test_pulse_ring_changes_the_frame(qapp) -> None:
    orb = _orb()
    try:
        orb.set_animated(False)
        rest = orb.grab().toImage()
        orb.set_pulse(0.45)
        assert orb.is_pulsing()
        pulsing = orb.grab().toImage()
        assert pulsing != rest
        orb.set_pulse(0.0)
        assert not orb.is_pulsing()
    finally:
        orb.close()


def test_pulse_animation_runs_when_animated(qapp) -> None:
    orb = _orb()
    try:
        orb.set_animated(True)
        orb.pulse()
        assert orb.is_pulsing()
        assert orb.pulse_progress() >= 0.0
    finally:
        orb.close()


def test_pulse_skipped_with_motion_off(qapp) -> None:
    orb = _orb()
    try:
        orb.set_animated(False)
        orb.pulse()
        assert not orb.is_pulsing()
    finally:
        orb.close()
