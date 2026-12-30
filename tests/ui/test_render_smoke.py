"""Render smoke coverage for theme switching on the full shell."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.main_window import MainWindow


def test_shell_renders_distinct_dark_and_light_frames(qapp, app_state) -> None:
    win = MainWindow(app_state)
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()

    win.set_theme("dark")
    qapp.processEvents()
    dark = win.grab().toImage()

    win.set_theme("light")
    qapp.processEvents()
    light = win.grab().toImage()

    assert not dark.isNull() and not light.isNull()
    assert dark.size() == light.size()
    sample = (win.width() // 2, win.height() // 2)
    assert dark.pixelColor(*sample) != light.pixelColor(*sample)
    win.close()
