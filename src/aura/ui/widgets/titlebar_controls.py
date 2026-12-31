"""Bevelled window-control tiles for the title bar."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QToolButton, QWidget

SHEEN_MS = 360


class WindowControlButton(QToolButton):
    """Title-bar control that catches hover light and sinks on press."""

    _tile = 32
    _icon_base = 14

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self._tile, self._tile)
        self.setIconSize(QSize(self._icon_base, self._icon_base))
        self._hover = 0.0
        self._sheen: float | None = None
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(SHEEN_MS)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)
        try:
            from aura.ui.motion import attach_hover_lift

            self._hover_lift = attach_hover_lift(self, base=self._icon_base, lift=2)
        except Exception:
            self._hover_lift = None

    def _on_hover_value(self, value: object) -> None:
        self._hover = float(value)  # type: ignore[arg-type]
        self.update()

    def _on_sheen_value(self, value: object) -> None:
        self._sheen = float(value)  # type: ignore[arg-type]
        self.update()

    def _clear_sheen(self) -> None:
        self._sheen = None
        self.update()

    def _animate_hover(self, target: float) -> None:
        from aura.ui.motion import motion_allowed

        self._hover_anim.stop()
        if not motion_allowed():
            self._hover = target
            self.update()
            return
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().enterEvent(event)
        self._animate_hover(1.0)
        self.play_sheen()

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().leaveEvent(event)
        self._animate_hover(0.0)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().mousePressEvent(event)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().mouseReleaseEvent(event)
        self.update()

    def play_sheen(self) -> None:
        from aura.ui.motion import motion_allowed

        if not motion_allowed():
            return
        self._sheen_anim.stop()
        self._sheen = 0.0
        self._sheen_anim.start()
        self.update()

    def is_sheening(self) -> bool:
        return self._sheen is not None

    def sheen_progress(self) -> float:
        return float(self._sheen or 0.0)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        if self._hover <= 0.001 and self._sheen is None and not self.isDown():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        radius = min(9.0, self.width() * 0.30)
        path.addRoundedRect(
            QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0), radius, radius
        )
        painter.setClipPath(path)
        if self.isDown():
            painter.fillRect(self.rect(), QColor(0, 0, 0, 22))
        if self._hover > 0.001:
            lip = QLinearGradient(QPointF(0.0, 0.0), QPointF(0.0, 8.0))
            lip.setColorAt(0.0, QColor(255, 255, 255, int(46 * self._hover)))
            lip.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(QRectF(0.0, 0.0, float(self.width()), 8.0), lip)
        if self._sheen is not None:
            band = self.width() * 1.1
            center = -band + 2.2 * band * self._sheen
            sheen = QLinearGradient(
                QPointF(center - band * 0.5, 0.0),
                QPointF(center + band * 0.5, float(self.height())),
            )
            sheen.setColorAt(0.0, QColor(255, 255, 255, 0))
            sheen.setColorAt(0.5, QColor(255, 255, 255, 52))
            sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(self.rect(), sheen)
        painter.end()


class PanelControlButton(WindowControlButton):
    """Slim dock-header tile (maximize, close, overflow)."""

    _tile = 22
    _icon_base = 12
