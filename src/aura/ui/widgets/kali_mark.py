"""The KALI logo: the bundled aurora mark from ``assets/kali.svg``.

One asset is the source of truth for the mark everywhere it appears: the
menu-bar brand mark, the splash emblem, the welcome badge and the app icon.
Consumers draw it through ``paint_kali_mark`` or ``mark_pixmap`` so every
surface renders the exact same artwork at crisp device-pixel ratios.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import QPainter, QPainterPath, QPixmap, QPointF, QPolygonF, QRectF, Qt
from aura.ui.widgets.art_assets import brand_logo_pixmap

DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")


def paint_kali_mark(
    painter: QPainter,
    rect: QRectF,
    tokens: dict[str, Any] | None = None,
    *,
    tile: bool = True,
    phase: float | None = None,
) -> None:
    """Paint the KALI mark inside ``rect`` (kept square and centred)."""
    box_in = QRectF(rect)
    side = float(min(box_in.width(), box_in.height()))
    if side <= 1.0:
        return
    mark = brand_logo_pixmap(max(8, int(round(side))))
    if mark.isNull():
        return
    ox = box_in.left() + (box_in.width() - side) / 2.0
    oy = box_in.top() + (box_in.height() - side) / 2.0
    target = QRectF(ox, oy, side, side)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawPixmap(target, mark, QRectF(mark.rect()))

    if phase is not None:
        # A soft diagonal glint crossing the tile while the mark breathes.
        clip = QPainterPath()
        radius = side * (17.0 / 64.0)
        clip.addRoundedRect(target, radius, radius)
        painter.setClipPath(clip)
        sweep = (phase * 0.35) % 1.0
        x = target.left() + (-0.35 + sweep * 1.7) * side
        band = QPolygonF(
            [
                QPointF(x, target.top()),
                QPointF(x + side * 0.22, target.top()),
                QPointF(x + side * 0.02, target.bottom()),
                QPointF(x - side * 0.20, target.bottom()),
            ]
        )
        painter.setOpacity(0.16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(Qt.GlobalColor.white)
        painter.drawPolygon(band)
    painter.restore()


def mark_pixmap(
    size: int,
    tokens: dict[str, Any] | None = None,
    *,
    tile: bool = True,
    ratio: float = 2.0,
) -> QPixmap:
    """Render the mark to a crisp device-pixel-ratio pixmap."""
    scale = max(2, int(round(ratio)))
    return brand_logo_pixmap(max(8, int(round(size))), scale=scale)
