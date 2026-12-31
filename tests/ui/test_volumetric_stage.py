"""Volumetric stage: floating glass panes in the live ambient layer."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QColor, QImage, QPainter, QRect, Qt
from aura.ui.theme.materials import DEPTH_MATERIALS
from aura.ui.widgets.ambient_backdrop import clear_ambient_cache, paint_ambient, paint_cursor_light
from aura.ui.widgets.volumetric_stage import paint_volumetric_stage


def _stage_frame(
    theme: str,
    seconds: float,
    size: tuple[int, int] = (520, 360),
    parallax: tuple[float, float] = (0.0, 0.0),
    intensity: float = 1.0,
) -> QImage:
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert (
        paint_volumetric_stage(
            painter,
            QRect(0, 0, size[0], size[1]),
            theme,
            seconds,
            parallax=parallax,
            intensity=intensity,
        )
        is True
    )
    painter.end()
    return image


def _lit_pixels(image: QImage) -> int:
    return sum(
        1
        for y in range(0, image.height(), 4)
        for x in range(0, image.width(), 4)
        if image.pixelColor(x, y) != QColor(0, 0, 0)
    )


def test_panes_animate_over_time(qapp) -> None:
    first = _stage_frame("aurora", 0.4)
    second = _stage_frame("aurora", 3.1)
    assert first != second


def test_panes_shift_with_pointer_parallax(qapp) -> None:
    centered = _stage_frame("aurora", 1.9)
    shifted = _stage_frame("aurora", 1.9, parallax=(0.9, -0.7))
    assert centered != shifted


def test_panes_quiet_down_with_intensity(qapp) -> None:
    full = _stage_frame("aurora", 1.3, intensity=1.0)
    quiet = _stage_frame("aurora", 1.3, intensity=0.3)
    assert _lit_pixels(full) > _lit_pixels(quiet)


def test_stage_renders_for_every_theme(qapp) -> None:
    for theme in DEPTH_MATERIALS:
        image = _stage_frame(theme, 1.6)
        assert _lit_pixels(image) > 0


def test_stage_skips_tiny_or_disabled_rects(qapp) -> None:
    image = QImage(60, 50, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert paint_volumetric_stage(painter, QRect(0, 0, 60, 50), "aurora", 1.0) is False
    painter.end()
    painter = QPainter(image)
    assert paint_volumetric_stage(painter, QRect(0, 0, 60, 50), "aurora", 1.0, enabled=False) is False
    painter.end()


def test_theme_wash_sweeps_across_the_room(qapp) -> None:
    from aura.ui.widgets.ambient_backdrop import paint_theme_wash

    def frame(progress: float) -> QImage:
        image = QImage(360, 200, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        assert paint_theme_wash(painter, QRect(0, 0, 360, 200), "aurora", progress) is True
        painter.end()
        return image

    early = frame(0.15)
    late = frame(0.75)
    assert early != late
    assert _lit_pixels(early) > 0 or _lit_pixels(late) > 0


def test_window_rim_travels_with_phase(qapp) -> None:
    from aura.ui.widgets.ambient_backdrop import paint_ambient_rim

    def frame(phase) -> QImage:
        image = QImage(360, 200, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        assert paint_ambient_rim(painter, QRect(0, 0, 360, 200), "aurora", phase=phase) is True
        painter.end()
        return image

    assert frame(0.0) != frame(6.0)
    assert frame(None) != frame(1.0)


def test_cursor_light_paints_at_pointer_and_skips_outside(qapp) -> None:
    def frame(position) -> QImage:
        image = QImage(300, 220, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        painted = paint_cursor_light(painter, QRect(0, 0, 300, 220), "aurora", position)
        painter.end()
        return image if painted else QImage()

    at_a = frame((90.0, 80.0))
    at_b = frame((220.0, 150.0))
    assert not at_a.isNull() and not at_b.isNull()
    assert at_a != at_b
    assert frame(None).isNull()
    assert frame((400.0, 400.0)).isNull()


def test_depth_of_field_keeps_near_panes_crisp_and_softens_far_panes(qapp) -> None:
    from aura.ui.widgets.volumetric_stage import _depth_focus

    assert _depth_focus(0.2) == 0.0
    assert _depth_focus(0.46) < _depth_focus(0.72) < _depth_focus(1.0)
    assert _depth_focus(1.0) == 1.0
    assert _stage_frame("aurora", 1.4) != _stage_frame("aurora", 2.8)


def test_ambient_live_layer_includes_volume(qapp) -> None:
    """The live ambient frame composites the volumetric layer on top."""
    clear_ambient_cache()

    def ambient(seconds: float) -> QImage:
        image = QImage(520, 360, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        assert paint_ambient(painter, QRect(0, 0, 520, 360), "aurora", phase=seconds) is True
        painter.end()
        return image

    assert ambient(0.9) != ambient(2.4)
