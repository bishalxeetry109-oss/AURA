"""Zen Mode depth curtain.

Entering or leaving Zen Mode hides or restores every chrome surface at once.
The real visibility changes stay immediate; this click-through overlay paints
a short-lived snapshot of the previous window on top, drifting slightly
forward and dissolving into the new layout while a soft vignette focuses the
workplane.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QEvent,
    QPainter,
    QPixmap,
    QPointF,
    QRadialGradient,
    QRectF,
    Qt,
    QVariantAnimation,
    QWidget,
)


class ZenCurtain(QWidget):
    """A click-through snapshot that dissolves the previous Zen state."""

    def __init__(
        self,
        host: QWidget,
        snapshot: QPixmap,
        tokens: dict[str, Any] | None = None,
        duration: int = 380,
    ) -> None:
        super().__init__(host)
        self._host = host
        self._pixmap = snapshot
        self._tokens = dict(tokens or {})
        self._progress = 0.0
        self._running = True
        self.setObjectName("zenCurtain")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        host.installEventFilter(self)
        self.follow_host()

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(max(80, int(duration)))
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_progress)
        self._anim.finished.connect(self._finish)

    def follow_host(self) -> None:
        try:
            self.setGeometry(self._host.rect())
            self.raise_()
        except RuntimeError:
            pass

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self._host and event.type() == QEvent.Type.Resize:
            self.follow_host()
        return super().eventFilter(obj, event)

    def progress(self) -> float:
        return float(self._progress)

    def is_active(self) -> bool:
        return self._running

    def animation(self) -> QVariantAnimation:
        return self._anim

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    def start(self) -> None:
        if self._pixmap.isNull() or self.width() < 8 or self.height() < 8:
            self._finish()
            return
        self.follow_host()
        self.show()
        self._anim.start()

    def _on_progress(self, value: Any) -> None:
        self.set_progress(float(value))

    def _finish(self) -> None:
        self._running = False
        self.hide()
        self.deleteLater()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        t = max(0.0, min(1.0, self._progress))
        if self._pixmap.isNull() or self.width() <= 0 or self.height() <= 0:
            return
        w, h = float(self.width()), float(self.height())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        scale = 1.0 + 0.035 * t
        painter.save()
        painter.setOpacity(max(0.0, 1.0 - t))
        painter.translate(w / 2.0, h / 2.0)
        painter.scale(scale, scale)
        painter.translate(-w / 2.0, -h / 2.0)
        painter.drawPixmap(0, 0, self._pixmap)
        painter.restore()

        vignette = 0.30 * (1.0 - t) * (0.55 + 0.45 * min(1.0, t * 4.0))
        if vignette > 0.01:
            grad = QRadialGradient(QPointF(w / 2.0, h / 2.0), max(w, h) * 0.72)
            grad.setColorAt(0.0, QColor(0, 0, 0, 0))
            grad.setColorAt(0.62, QColor(0, 0, 0, 0))
            grad.setColorAt(1.0, QColor(0, 0, 0, int(255 * vignette)))
            painter.fillRect(QRectF(0.0, 0.0, w, h), grad)

        accent = QColor(str(self._tokens.get("accent") or "#6c94f5"))
        if accent.isValid():
            rim = QColor(accent)
            rim.setAlphaF(max(0.0, 0.35 * (1.0 - t)))
            painter.setPen(rim)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0))
        painter.end()
