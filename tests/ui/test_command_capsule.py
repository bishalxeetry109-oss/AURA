"""The command capsule renders as an extruded, animated glass object."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import AURORA, DARK, LIGHT
from aura.ui.widgets.command_capsule import CommandCapsule


def _capsule(tokens: dict | None = None, *, width: int = 360, height: int = 24) -> CommandCapsule:
    capsule = CommandCapsule(tokens=tokens or AURORA)
    capsule.setText("\u2315  Search files or run a command")
    capsule.resize(width, height)
    return capsule


def _painted(image) -> int:
    return sum(
        1
        for y in range(image.height())
        for x in range(image.width())
        if image.pixelColor(x, y).alpha() > 0
    )


def test_capsule_paints_a_solid_glass_body(qapp) -> None:
    capsule = _capsule()
    try:
        image = capsule.grab().toImage()
        assert not image.isNull()
        assert image.pixelColor(180, 12).alpha() >= 220
        assert _painted(image) > 360 * 16
    finally:
        capsule.close()


def test_capsule_body_is_lit_from_the_top(qapp) -> None:
    capsule = _capsule()
    try:
        capsule.set_animated(False)
        image = capsule.grab().toImage()
        top = image.pixelColor(180, 4).lightness()
        bottom = image.pixelColor(180, 20).lightness()
        assert top >= bottom
    finally:
        capsule.close()


def test_capsule_sweep_animates_across_phase(qapp) -> None:
    capsule = _capsule()
    try:
        capsule.set_animated(True)
        capsule.set_phase(0.0)
        first = capsule.grab().toImage()
        capsule.set_phase(2.6)
        second = capsule.grab().toImage()
        assert first != second
    finally:
        capsule.close()


def test_capsule_motion_off_freezes_the_frame(qapp) -> None:
    capsule = _capsule()
    try:
        capsule.set_animated(False)
        capsule.set_phase(0.0)
        assert not capsule.is_animating()
        capsule.set_phase(2.6)
        assert capsule.is_animating() is False
    finally:
        capsule.close()


def test_capsule_hover_lifts_and_lights_the_body(qapp) -> None:
    capsule = _capsule()
    try:
        capsule.set_animated(False)
        capsule.set_phase(0.0)
        rest = capsule.grab().toImage()
        capsule.set_hovered(True)
        lifted = capsule.grab().toImage()
        assert rest != lifted
    finally:
        capsule.close()


def test_capsule_tokens_and_material_change_the_look(qapp) -> None:
    capsule = _capsule(DARK)
    try:
        capsule.set_animated(False)
        capsule.set_hovered(False)
        dark = capsule.grab().toImage()
        capsule.set_tokens(LIGHT)
        light = capsule.grab().toImage()
        assert dark != light

        capsule.set_theme("cyber")
        assert capsule.material()["motion_scale"] > 1.0
        capsule.set_theme("dark")
        assert capsule.material()["motion_scale"] == 1.0
    finally:
        capsule.close()


def test_capsule_label_keeps_the_magnifier_glyph_for_a11y(qapp) -> None:
    capsule = _capsule()
    try:
        assert capsule.text().startswith("\u2315")
    finally:
        capsule.close()


def test_capsule_renders_when_tiny(qapp) -> None:
    capsule = _capsule(width=40, height=16)
    try:
        assert not capsule.grab().toImage().isNull()
    finally:
        capsule.close()


def test_main_window_hosts_the_capsule_and_themes_it(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        win.show()
        qapp.processEvents()
        assert isinstance(win.command_center, CommandCapsule)
        assert win.command_center._material == win.command_center.material()
        assert win.command_center._tokens.get("accent") == win._tokens.get("accent")
        assert win.command_center.is_animating() == bool(win._motion_ok)
    finally:
        win.close()


def test_capsule_busy_state_pulses_the_rim(qapp) -> None:
    capsule = _capsule()
    try:
        capsule.set_animated(True)
        capsule.set_hovered(False)
        capsule.set_phase(0.4)
        idle = capsule.grab().toImage()
        capsule.set_busy(True)
        assert capsule.is_busy()
        busy_a = capsule.grab().toImage()
        assert busy_a != idle
        capsule.set_phase(1.6)
        busy_b = capsule.grab().toImage()
        assert busy_b != busy_a
        capsule.set_busy(False)
        assert not capsule.is_busy()
    finally:
        capsule.close()


def test_main_window_busy_status_pulses_the_capsule(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        win._set_agent_status("Thinking")
        assert win.command_center.is_busy()
        win._set_agent_status("Ready")
        assert not win.command_center.is_busy()
    finally:
        win.close()
