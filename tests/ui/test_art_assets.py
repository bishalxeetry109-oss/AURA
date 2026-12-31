"""Generated artwork registry contract for the 3D shell."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:  # pragma: no cover - non-Qt test environments
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import THEMES
from aura.ui.widgets.art_assets import (
    CRYSTAL_ORB,
    CRYSTAL_PRISM,
    ROOM_DARK,
    ROOM_LIGHT,
    art_pixmap,
    clear_art_cache,
    paint_centered_pixmap,
    room_art_for,
    room_art_name,
)

ASSET_DIR = Path(__file__).resolve().parents[2] / "src" / "aura" / "ui" / "assets" / "images"
GENERATED = (
    ROOM_DARK,
    ROOM_LIGHT,
    "aurora-room-cyber.jpg",
    "aurora-room-nord.jpg",
    "aurora-room-obsidian.jpg",
    "aurora-room-kali.jpg",
    "aurora-room-solar.jpg",
    CRYSTAL_ORB,
    CRYSTAL_PRISM,
    "kali-icon.png",
    "kali-icon.ico",
)


def test_generated_artwork_files_all_ship() -> None:
    for name in GENERATED:
        path = ASSET_DIR / name
        assert path.is_file(), f"missing generated artwork: {name}"
        assert path.stat().st_size > 1_000


def test_artwork_loads_into_pixmaps(qapp) -> None:
    clear_art_cache()
    for name in GENERATED:
        pixmap = art_pixmap(name)
        assert not pixmap.isNull(), f"failed to decode {name}"
    clear_art_cache()


def test_every_theme_resolves_a_room_plate(qapp) -> None:
    for theme in THEMES:
        name = room_art_name(theme)
        assert name.startswith("aurora-room-")
        assert not room_art_for(theme).isNull()
    assert room_art_name("cyber") == "aurora-room-cyber.jpg"
    assert room_art_name("solar") == "aurora-room-solar.jpg"
    assert room_art_name("unknown-theme") == ROOM_DARK
    assert room_art_name("light") == ROOM_LIGHT


def test_centered_pixmap_is_null_safe(qapp) -> None:
    from aura.ui.qt import QImage, QPainter, QPixmap

    image = QImage(32, 32, QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    try:
        assert paint_centered_pixmap(painter, 16.0, 16.0, 24.0, QPixmap()) is False
        assert paint_centered_pixmap(painter, 16.0, 16.0, 0.0, art_pixmap(CRYSTAL_ORB)) is False
    finally:
        painter.end()
