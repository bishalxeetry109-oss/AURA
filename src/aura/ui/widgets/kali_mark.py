"""The KALI logo: the bundled aurora mark from ``assets/kali.svg``.

One asset is the source of truth for the mark everywhere it appears: the
menu-bar brand mark, the splash emblem, the welcome badge and the app icon.
Consumers draw it through ``paint_kali_mark`` or ``mark_pixmap`` so every
surface renders the exact same artwork at crisp device-pixel ratios.

Below ``COMPACT_LIMIT`` pixels the orbit ring and node drop out and the K
thickens into an optical-size variant, so the mark stays legible at 16 px in
the title strip and the taskbar.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QPointF,
    QPolygonF,
    QRectF,
    Qt,
)
from aura.ui.widgets.art_assets import brand_logo_pixmap

COMPACT_LIMIT = 22

_COMPACT_OUTLINE = (
    (14.0, 12.0),
    (26.0, 12.0),
    (26.0, 25.0),
    (41.0, 12.0),
    (53.0, 12.0),
    (35.0, 30.5),
    (53.0, 52.0),
    (41.0, 52.0),
    (26.0, 36.0),
    (26.0, 52.0),
    (14.0, 52.0),
)


def _paint_compact_mark(painter: QPainter, box: QRectF, side: float) -> None:
    """Optical-size variant: thick K on the aurora tile, no orbit ring."""
    radius = side * (15.0 / 64.0)
    tile = QPainterPath()
    tile.addRoundedRect(box, radius, radius)
    bg = QLinearGradient(box.topLeft(), box.bottomRight())
    bg.setColorAt(0.0, QColor("#2b1b6b"))
    bg.setColorAt(0.5, QColor("#4d3cf0"))
    bg.setColorAt(1.0, QColor("#12c4e2"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(bg)
    painter.drawPath(tile)

    unit = side / 64.0
    k_path = QPainterPath()
    k_path.addPolygon(
        QPolygonF([QPointF(box.left() + x * unit, box.top() + y * unit) for x, y in _COMPACT_OUTLINE])
    )
    k_path.closeSubpath()
    painter.save()
    painter.translate(2.2 * unit, 2.6 * unit)
    painter.setBrush(QColor(10, 14, 60, 210))
    painter.drawPath(k_path)
    painter.restore()
    face = QLinearGradient(
        QPointF(box.left() + 20 * unit, box.top() + 12 * unit),
        QPointF(box.left() + 44 * unit, box.top() + 52 * unit),
    )
    face.setColorAt(0.0, QColor("#ffffff"))
    face.setColorAt(0.6, QColor("#e8f5ff"))
    face.setColorAt(1.0, QColor("#a5d8ff"))
    painter.setBrush(face)
    painter.drawPath(k_path)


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
    ox = box_in.left() + (box_in.width() - side) / 2.0
    oy = box_in.top() + (box_in.height() - side) / 2.0
    target = QRectF(ox, oy, side, side)
    if side < COMPACT_LIMIT:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _paint_compact_mark(painter, target, side)
        painter.restore()
        return
    mark = brand_logo_pixmap(max(8, int(round(side))))
    if mark.isNull():
        return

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
    logical = max(8, int(round(size)))
    if logical < COMPACT_LIMIT:
        px = logical * scale
        image = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _paint_compact_mark(painter, QRectF(0.0, 0.0, float(px), float(px)), float(px))
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(float(scale))
        return pixmap
    return brand_logo_pixmap(logical, scale=scale)
