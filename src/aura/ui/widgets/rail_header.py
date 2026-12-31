"""Milled rail header for dock title bars.

The Explorer dock header used to be a flat translucent stripe. This widget
keeps the QSS body so every theme still owns the palette, then lays a rounded
glass lid over it: a top specular lip, a vertical light falloff across the
face, an accent latch under the lip and a contact shadow along the bottom
edge. Labels and buttons on top stay flat and crisp.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPointF,
    QRectF,
    QStyle,
    QStyleOption,
    Qt,
    QWidget,
)
from aura.ui.theme.tokens import active_tokens

_HEADER_RADIUS = 13.0


def paint_rail_header(
    painter: QPainter,
    rect: QRectF,
    tokens: dict[str, Any] | None = None,
) -> None:
    """Paint the milled lid cues for one rail title bar."""
    tokens = tokens or active_tokens()
    width = float(rect.width())
    height = float(rect.height())
    if width < 8.0 or height < 6.0:
        return
    light = QColor(str(tokens.get("bg") or "#121316")).lightness() > 128
    accent = QColor(str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9"))

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setClipRect(rect)

    radius = min(_HEADER_RADIUS, height / 2.0)
    lid = QPainterPath()
    lid.addRoundedRect(rect, radius, radius)

    painter.save()
    painter.setClipPath(lid)
    face = QLinearGradient(QPointF(rect.left(), rect.top()), QPointF(rect.left(), rect.bottom()))
    face.setColorAt(0.0, QColor(255, 255, 255, 150 if light else 46))
    face.setColorAt(0.52, QColor(255, 255, 255, 26 if light else 12))
    face.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(face)
    painter.drawRect(rect)

    shade = QLinearGradient(QPointF(rect.left(), rect.top()), QPointF(rect.left(), rect.bottom()))
    shade.setColorAt(0.0, QColor(0, 0, 0, 0))
    shade.setColorAt(0.66, QColor(0, 0, 0, 0))
    shade.setColorAt(1.0, QColor(0, 0, 0, 34 if light else 84))
    painter.setBrush(shade)
    painter.drawRect(rect)
    painter.restore()

    lip = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
    lip.setColorAt(0.0, QColor(255, 255, 255, 0))
    lip.setColorAt(0.16, QColor(255, 255, 255, 230 if light else 132))
    lip.setColorAt(0.6, QColor(255, 255, 255, 66 if light else 46))
    lip.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.fillRect(QRectF(rect.left(), rect.top(), width, 1.4), lip)

    latch_width = min(92.0, max(28.0, width * 0.3))
    latch = QRectF(rect.left() + 10.0, rect.top() + height - 2.4, latch_width, 1.8)
    latch_grad = QLinearGradient(latch.left(), 0.0, latch.right(), 0.0)
    latch_grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
    latch_grad.setColorAt(0.2, QColor(accent.red(), accent.green(), accent.blue(), 220 if light else 214))
    latch_grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
    painter.fillRect(latch, latch_grad)

    groove = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
    groove.setColorAt(0.0, QColor(0, 0, 0, 0))
    groove.setColorAt(0.5, QColor(0, 0, 0, 110 if light else 200))
    groove.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(QRectF(rect.left(), rect.bottom() - 1.8, width, 1.8), groove)
    painter.restore()


class RailHeaderSlab(QWidget):
    """Dock title bar painted as a milled lid above the dock paint."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tokens: dict[str, Any] | None = None

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens) if tokens else None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        option = QStyleOption()
        option.initFrom(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, option, painter, self)
        paint_rail_header(painter, QRectF(self.rect()), self._tokens)
        painter.end()
