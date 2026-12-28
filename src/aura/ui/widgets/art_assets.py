"""Generated 3D artwork registry for the KALI shell.

The premium plates under ``aura/ui/assets/images`` (rendered by
``scripts/generate_art_assets.py``) are loaded once and cached. Every helper is
null-safe: if an asset is missing the callers fall back to their pure-painted
look so the shell never breaks on a trimmed install.
"""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import QImage, QPainter, QPixmap, QRectF, Qt
from aura.ui.theme.palettes import LIGHT_THEMES

try:
    from PySide6.QtSvg import QSvgRenderer  # type: ignore
except Exception:  # pragma: no cover - fallback binding
    try:
        from PyQt6.QtSvg import QSvgRenderer  # type: ignore
    except Exception:
        QSvgRenderer = None  # type: ignore

_IMAGE_DIR = Path(__file__).resolve().parent.parent / "assets" / "images"
_LOGO_SVG = Path(__file__).resolve().parent.parent / "assets" / "kali.svg"
_CACHE: dict[str, QPixmap] = {}
_LOGO_CACHE: dict[tuple[int, int], QPixmap] = {}

ROOM_DARK = "aurora-room-dark.jpg"
ROOM_LIGHT = "aurora-room-light.jpg"
CRYSTAL_ORB = "crystal-orb.png"
CRYSTAL_PRISM = "crystal-prism.png"

ROOM_THEME_FILES = {
    "light": ROOM_LIGHT,
    "solar": "aurora-room-solar.jpg",
    "sakura": "aurora-room-sakura.jpg",
    "cyber": "aurora-room-cyber.jpg",
    "nord": "aurora-room-nord.jpg",
    "obsidian": "aurora-room-obsidian.jpg",
    "kali": "aurora-room-kali.jpg",
}


def art_pixmap(name: str) -> QPixmap:
    """Load (and cache) one generated artwork asset, or a null pixmap."""
    cached = _CACHE.get(name)
    if cached is not None:
        return cached
    path = _IMAGE_DIR / name
    pixmap = QPixmap(str(path)) if path.is_file() else QPixmap()
    _CACHE[name] = pixmap
    return pixmap


def clear_art_cache() -> None:
    _CACHE.clear()
    _LOGO_CACHE.clear()


def brand_logo_pixmap(size: int = 64, *, scale: int = 3) -> QPixmap:
    """Render the bundled Kali logo SVG to a crisp high-DPI pixmap."""
    key = max(8, int(size))
    scale = max(1, int(scale))
    cached = _LOGO_CACHE.get((key, scale))
    if cached is not None:
        return cached
    if not _LOGO_SVG.is_file() or QSvgRenderer is None:
        return QPixmap()
    renderer = QSvgRenderer(str(_LOGO_SVG))
    if not renderer.isValid():
        return QPixmap()
    image = QImage(key * scale, key * scale, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, key * scale, key * scale))
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(float(scale))
    _LOGO_CACHE[(key, scale)] = pixmap
    return pixmap


def theme_is_light(theme: str | None) -> bool:
    return str(theme or "").lower() in LIGHT_THEMES


def room_art_name(theme: str | None) -> str:
    """Asset filename for the active theme, falling back to the family plate."""
    key = str(theme or "").lower()
    candidate = ROOM_THEME_FILES.get(key)
    if candidate and (_IMAGE_DIR / candidate).is_file():
        return candidate
    return ROOM_LIGHT if key in LIGHT_THEMES else ROOM_DARK


def room_art_for(theme: str | None) -> QPixmap:
    """The ambient room plate that matches the active palette family."""
    return art_pixmap(room_art_name(theme))


def draw_cover(painter, rect: QRectF, pixmap: QPixmap, opacity: float = 1.0) -> bool:
    """Paint ``pixmap`` cover-fitted (centred, cropped) into ``rect``."""
    if pixmap.isNull() or rect.width() <= 0 or rect.height() <= 0:
        return False
    ratio = QRectF(pixmap.rect()).width() / max(1.0, QRectF(pixmap.rect()).height())
    target_ratio = rect.width() / rect.height()
    if ratio > target_ratio:
        height = rect.height()
        width = height * ratio
    else:
        width = rect.width()
        height = width / ratio
    target = QRectF(
        rect.left() + (rect.width() - width) / 2.0,
        rect.top() + (rect.height() - height) / 2.0,
        width,
        height,
    )
    painter.save()
    painter.setOpacity(max(0.0, min(1.0, float(opacity))))
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
    painter.restore()
    return True


def paint_centered_pixmap(
    painter,
    center_x: float,
    center_y: float,
    size: float,
    pixmap: QPixmap,
    *,
    rotation: float = 0.0,
    opacity: float = 1.0,
) -> bool:
    """Draw a square artwork asset rotated around its centre."""
    if pixmap.isNull() or size <= 0:
        return False
    painter.save()
    painter.setOpacity(max(0.0, min(1.0, float(opacity))))
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.translate(center_x, center_y)
    if rotation:
        painter.rotate(rotation)
    target = QRectF(-size / 2.0, -size / 2.0, size, size)
    painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
    painter.restore()
    return True
