"""Glass icon pack: duotone SVG assets rendered with a soft 3D glow.

Each icon lives in ``ui/assets/icons/<name>.svg`` and is tinted to the active
theme colour at render time. Icons are rendered at 2x with an under-glow and a
top specular pass, then cached so the activity rail and title controls stay
cheap to repaint.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from aura.ui.qt import QByteArray, QIcon, QImage, QPainter, QPixmap, QRect, Qt

try:
    from PySide6.QtSvg import QSvgRenderer  # type: ignore
except Exception:  # pragma: no cover - PyQt6 fallback
    try:
        from PyQt6.QtSvg import QSvgRenderer  # type: ignore
    except Exception:
        QSvgRenderer = None  # type: ignore

ICON_DIR = Path(__file__).absolute().parent.parent / "assets" / "icons"
_SCALE = 2


def icon_names() -> tuple[str, ...]:
    if not ICON_DIR.is_dir():
        return ()
    return tuple(sorted(p.stem for p in ICON_DIR.glob("*.svg")))


def icon_source(name: str) -> str:
    path = ICON_DIR / f"{name}.svg"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


@lru_cache(maxsize=256)
def _render_pixmap(name: str, color: str, size: int, glow: bool) -> QPixmap:
    source = icon_source(name)
    if not source or QSvgRenderer is None:
        return QPixmap()
    svg = source.replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        return QPixmap()
    px = max(8, int(size) * _SCALE)
    image = QImage(px, px, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if glow:
        for dy in (2, 4):
            painter.save()
            painter.setOpacity(0.35)
            renderer.render(painter, QRect(-1, dy, px + 2, px))
            painter.restore()
    renderer.render(painter, QRect(0, 0, px, px))
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(_SCALE)
    return pixmap


def icon_pixmap(name: str, color: str = "#8b8e96", size: int = 22, glow: bool = True) -> QPixmap:
    return _render_pixmap(name, color, int(size), bool(glow))


def icon_icon(name: str, color: str = "#8b8e96", size: int = 22, glow: bool = True) -> QIcon:
    pixmap = _render_pixmap(name, color, int(size), bool(glow))
    return QIcon(pixmap) if not pixmap.isNull() else QIcon()


def has_icon(name: str) -> bool:
    return (ICON_DIR / f"{name}.svg").is_file()
