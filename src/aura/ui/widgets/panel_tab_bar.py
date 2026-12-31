"""Extruded glass slab tabs for the bottom panel (Terminal / Problems / …).

Inactive panel tabs read as recessed glass keys: a soft contact shadow, a
top-lit shaded face, a specular top lip and a small accent lift on hover.
The native paint path still owns geometry, icons, labels and the selected
pill, so keyboard behaviour and hit targets are unchanged.
"""
from __future__ import annotations

import math

from aura.ui.qt import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QRectF,
    Qt,
    QTabBar,
)
from aura.ui.theme.materials import foreground_for
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.primitives import sheen_animation, sheen_duration_for


class PanelTabBar(QTabBar):
    """QTabBar that overlays recessed slab silhouettes on inactive tabs."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._hover_index = -1
        self._theme_name = "dark"
        self._sheen = 0.0
        self._sheen_anim = sheen_animation(self)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self.setMouseTracking(True)

    def hover_index(self) -> int:
        return self._hover_index

    def set_theme_name(self, theme: str | None) -> None:
        self._theme_name = str(theme or "dark")

    def sheen_level(self) -> float:
        return float(self._sheen)

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def _start_hover_sheen(self) -> None:
        rate = float(foreground_for(self._theme_name).get("glint_rate", 1.0))
        self._sheen_anim.stop()
        self._sheen_anim.setDuration(sheen_duration_for(rate))
        self._sheen = 0.0
        self._sheen_anim.start()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        index = self.tabAt(event.position().toPoint())
        if index != self._hover_index:
            self._hover_index = index
            self._sheen_anim.stop()
            self._sheen = 0.0
            if index >= 0 and self.isEnabled():
                self._start_hover_sheen()
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._hover_index != -1:
            self._hover_index = -1
            self._sheen_anim.stop()
            self._sheen = 0.0
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        tokens = active_tokens()
        accent = QColor(str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9"))
        light = QColor(str(tokens.get("bg") or "#121316")).lightness() > 128
        current = self.currentIndex()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.save()
        for index in range(self.count()):
            if index == current:
                continue
            rect = self.tabRect(index)
            if rect.width() < 16 or rect.height() < 14:
                continue
            hovered = index == self._hover_index and self.isEnabled()
            lift = 1.0 if hovered else 0.0
            body = QRectF(rect).adjusted(1.5, 4.5 - 0.8 * lift, -1.5, -1.6)
            radius = max(3.0, min(9.0, body.height() / 3.4))
            path = QPainterPath()
            path.addRoundedRect(body, radius, radius)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, int((26 if light else 56) + 20 * lift)))
            painter.drawRoundedRect(body.translated(0.0, 2.0 + 1.4 * lift), radius, radius)
            if hovered:
                halo = QColor(accent)
                halo.setAlpha(34 if light else 48)
                painter.setBrush(halo)
                painter.drawRoundedRect(body, radius, radius)

            painter.save()
            painter.setClipPath(path)
            face = QLinearGradient(body.topLeft(), body.bottomLeft())
            face.setColorAt(0.0, QColor(255, 255, 255, int((20 if light else 18) + 12 * lift)))
            face.setColorAt(0.46, QColor(255, 255, 255, 0))
            face.setColorAt(0.72, QColor(0, 0, 0, 0))
            face.setColorAt(1.0, QColor(0, 0, 0, int((20 if light else 42) + 8 * lift)))
            painter.setBrush(face)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(body, radius, radius)
            painter.restore()

            lip = QColor(255, 255, 255, int((105 if light else 44) * (1.0 if hovered else 0.66)))
            painter.setPen(QPen(lip, 1.0))
            y_top = body.top() + 0.5
            painter.drawLine(
                QPointF(body.left() + radius + 1.0, y_top),
                QPointF(body.right() - radius - 1.0, y_top),
            )
            if hovered:
                edge = QColor(accent)
                edge.setAlpha(170)
                painter.setPen(QPen(edge, 1.4))
            else:
                painter.setPen(QPen(QColor(0, 0, 0, 46 if light else 78), 1.0))
            painter.drawLine(
                QPointF(body.left() + radius + 1.0, body.bottom() - 0.5),
                QPointF(body.right() - radius - 1.0, body.bottom() - 0.5),
            )
        painter.restore()
        self._paint_hover_sheen(painter)
        painter.end()

    def _paint_hover_sheen(self, painter: QPainter) -> None:
        t = self._sheen
        if self._hover_index < 0 or t <= 0.0 or t >= 0.999:
            return
        rect = self.tabRect(self._hover_index)
        if rect.width() < 16 or rect.height() < 14:
            return
        fade = math.sin(math.pi * t)
        if fade <= 0.01:
            return
        body = QRectF(rect).adjusted(1.5, 4.0, -1.5, -1.6)
        radius = max(3.0, min(9.0, body.height() / 3.4))
        path = QPainterPath()
        path.addRoundedRect(body, radius, radius)
        band = max(12.0, body.width() * 0.26)
        x = body.left() - band + (body.width() + band * 2.0) * t
        grad = QLinearGradient(x - band, body.top(), x + band, body.bottom())
        grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        grad.setColorAt(0.5, QColor(255, 255, 255, int(56 * fade)))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.save()
        painter.setClipPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRect(body)
        painter.restore()
