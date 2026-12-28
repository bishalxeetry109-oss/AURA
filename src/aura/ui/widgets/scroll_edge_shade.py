"""Soft shade at the top and bottom edges of a scrolling surface.

Content that continues past the frame fades into the room instead of ending at
a hard cut, a small but effective depth cue. The overlay is click-through and
paints nothing when the view does not scroll.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import QColor, QLinearGradient, QPainter, QPointF, Qt, QWidget
from aura.ui.theme.tokens import active_tokens


class ScrollEdgeShade(QWidget):
    """Click-through top/bottom edge shade for a QScrollArea viewport."""

    def __init__(self, scroll_area: Any, *, edge: int = 22, axis: str = "vertical") -> None:
        super().__init__(scroll_area.viewport())
        self._scroll = scroll_area
        self._edge = int(edge)
        self._axis = axis if axis in {"vertical", "horizontal", "both"} else "vertical"
        self.setObjectName("scrollEdgeShade")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        viewport = scroll_area.viewport()
        if viewport is not None:
            viewport.installEventFilter(self)
        roles = []
        if self._axis in {"vertical", "both"}:
            roles.append("vertical")
        if self._axis in {"horizontal", "both"}:
            roles.append("horizontal")
        for role in roles:
            bar = getattr(scroll_area, f"{role}ScrollBar", lambda: None)()
            if bar is not None:
                bar.valueChanged.connect(self.update)
                bar.rangeChanged.connect(self._sync)
        self._sync()

    def _sync(self, *_args) -> None:
        viewport = self._scroll.viewport()
        if viewport is None:
            return
        try:
            self.setGeometry(viewport.rect())
            self.raise_()
        except RuntimeError:
            return
        self.update()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self._scroll.viewport() and event.type() in (
            event.Type.Resize,
            event.Type.Show,
        ):
            self._sync()
        return super().eventFilter(obj, event)

    def _shade_alpha(self) -> int:
        tokens = active_tokens()
        bg = QColor(str(tokens.get("bg") or "#121316"))
        return 30 if bg.isValid() and bg.lightness() > 128 else 82

    def _paint_vertical(self, painter: QPainter, alpha: int) -> None:
        bar = self._scroll.verticalScrollBar()
        if bar is None or bar.maximum() <= 0:
            return
        edge = float(min(self._edge, self.height() // 2))
        if edge <= 0.0:
            return
        if bar.value() > bar.minimum():
            top = QLinearGradient(QPointF(0.0, 0.0), QPointF(0.0, edge))
            top.setColorAt(0.0, QColor(0, 0, 0, alpha))
            top.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(self.rect().adjusted(0, 0, 0, -(self.height() - int(edge))), top)
        if bar.value() < bar.maximum():
            bottom = QLinearGradient(QPointF(0.0, self.height() - edge), QPointF(0.0, self.height()))
            bottom.setColorAt(0.0, QColor(0, 0, 0, 0))
            bottom.setColorAt(1.0, QColor(0, 0, 0, alpha))
            painter.fillRect(self.rect().adjusted(0, self.height() - int(edge), 0, 0), bottom)

    def _paint_horizontal(self, painter: QPainter, alpha: int) -> None:
        bar = self._scroll.horizontalScrollBar()
        if bar is None or bar.maximum() <= 0:
            return
        edge = float(min(self._edge, self.width() // 2))
        if edge <= 0.0:
            return
        if bar.value() > bar.minimum():
            left = QLinearGradient(QPointF(0.0, 0.0), QPointF(edge, 0.0))
            left.setColorAt(0.0, QColor(0, 0, 0, alpha))
            left.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(self.rect().adjusted(0, 0, -(self.width() - int(edge)), 0), left)
        if bar.value() < bar.maximum():
            right = QLinearGradient(QPointF(self.width() - edge, 0.0), QPointF(self.width(), 0.0))
            right.setColorAt(0.0, QColor(0, 0, 0, 0))
            right.setColorAt(1.0, QColor(0, 0, 0, alpha))
            painter.fillRect(self.rect().adjusted(self.width() - int(edge), 0, 0, 0), right)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self.width() <= 0 or self.height() <= 0:
            return
        alpha = self._shade_alpha()
        painter = QPainter(self)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._axis in {"vertical", "both"}:
            self._paint_vertical(painter, alpha)
        if self._axis in {"horizontal", "both"}:
            self._paint_horizontal(painter, alpha)
        painter.end()
