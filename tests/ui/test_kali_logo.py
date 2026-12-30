"""KALI logo system: one mark renders everywhere it ships."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QColor, QImage, QPainter, QRectF
from aura.ui.widgets.kali_mark import mark_pixmap, paint_kali_mark

ASSETS = Path(__file__).resolve().parents[2] / "src" / "aura" / "ui" / "assets"


def _canvas() -> QImage:
    image = QImage(128, 128, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    return image


def test_mark_paints_a_full_tile(qapp) -> None:
    image = _canvas()
    painter = QPainter(image)
    paint_kali_mark(painter, QRectF(4, 4, 120, 120))
    painter.end()
    assert image.pixelColor(64, 22).alpha() > 0
    assert image.pixelColor(64, 64).alpha() > 0
    assert image.pixelColor(64, 64) != QColor(0, 0, 0, 0)


def test_mark_survives_a_tiny_rect(qapp) -> None:
    image = _canvas()
    painter = QPainter(image)
    paint_kali_mark(painter, QRectF(0, 0, 4, 4))
    painter.end()
    assert image.pixelColor(64, 64).alpha() == 0


def test_compact_variant_paints_the_tile_without_the_orbit(qapp) -> None:
    from aura.ui.widgets.kali_mark import COMPACT_LIMIT

    assert COMPACT_LIMIT == 22
    image = _canvas()
    painter = QPainter(image)
    paint_kali_mark(painter, QRectF(32, 32, 16, 16))
    painter.end()
    assert image.pixelColor(40, 40).alpha() > 0
    ring = image.pixelColor(34, 40)
    assert ring.alpha() > 0
    assert ring.lightness() < 200


def test_mark_pixmap_is_hidpi_and_square(qapp) -> None:
    pixmap = mark_pixmap(16)
    assert not pixmap.isNull()
    assert pixmap.width() == 32
    assert pixmap.devicePixelRatio() == 2.0
    assert pixmap.width() == pixmap.height()


def test_mark_phase_sweep_changes_the_frame(qapp) -> None:
    calm = _canvas()
    painter = QPainter(calm)
    paint_kali_mark(painter, QRectF(4, 4, 120, 120), phase=0.0)
    painter.end()
    swept = _canvas()
    painter = QPainter(swept)
    paint_kali_mark(painter, QRectF(4, 4, 120, 120), phase=0.6)
    painter.end()
    assert calm != swept


def test_bundled_svg_matches_the_mark_geometry() -> None:
    text = (ASSETS / "kali.svg").read_text(encoding="utf-8")
    assert "kaliBg" in text
    assert "kaliOrbit" in text
    assert "kaliK" in text
    assert "rotate(-22)" in text


def test_app_icon_ships_at_multiple_sizes() -> None:
    images = ASSETS / "images"
    assert (images / "kali-icon.png").is_file()
    ico = images / "kali-icon.ico"
    assert ico.is_file()
    raw = ico.read_bytes()
    assert raw[:4] == b"\x00\x00\x01\x00"
    count = int.from_bytes(raw[4:6], "little")
    assert count >= 5, "the icon should carry several sizes"


def test_wordmark_lockups_ship_for_both_grounds() -> None:
    wordmarks = ASSETS.parent.parent.parent.parent / "docs" / "assets"
    for name in ("kali-wordmark-light.png", "kali-wordmark-dark.png"):
        path = wordmarks / name
        assert path.is_file(), f"missing wordmark: {name}"
        assert path.stat().st_size > 10_000


def test_art_generator_renders_the_brand_icon_for_every_size(qapp) -> None:
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("generate_art_assets", root / "scripts" / "generate_art_assets.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["generate_art_assets"] = module
    spec.loader.exec_module(module)
    for size in (16, 48, 256):
        icon = module.render_app_icon(size)
        assert icon.size == (size, size)
        assert icon.getpixel((size // 2, size // 2))[3] > 200
        assert icon.getpixel((0, 0))[3] == 0, "the tile corners stay rounded and transparent"


def test_animated_svg_mark_ships_with_reduced_motion_guard() -> None:
    assets = ASSETS.parent.parent.parent.parent / "docs" / "assets"
    animated = assets / "kali-mark-animated.svg"
    assert animated.is_file()
    text = animated.read_text(encoding="utf-8")
    assert "kali-glint" in text
    assert "prefers-reduced-motion" in text
    assert "<script" not in text
