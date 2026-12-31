"""Dialog rise overlay.

Dialogs fade in with ``windowOpacity``. ``DialogRise`` adds a matching
depth beat: a click-through snapshot of the dialog settles from a slightly
smaller, lower position into place while a single accent glint crosses the
top edge. The real content underneath stays flat and interactive.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QEvent,
    QLinearGradient,
    QPainter,
    QPixmap,
    QPoint,
    QRectF,
    Qt,
    QVariantAnimation,
    QWidget,
)


class DialogRise(QWidget):
    """A short-lived snapshot that settles a dialog into place."""

    def __init__(
        self,
        host: QWidget,
        duration: int = 220,
        tokens: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(host)
        self._host = host
        self._tokens = dict(tokens or {})
        self._pixmap = QPixmap()
        self._progress = 0.0
        self._running = True
        self.setObjectName("dialogRise")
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
        try:
            self._pixmap = self._host.grab()
        except RuntimeError:
            self._pixmap = QPixmap()
        if self._pixmap.isNull() or self.width() < 16 or self.height() < 16:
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
        scale = 0.975 + 0.025 * t
        offset = 10.0 * (1.0 - t)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(0.3 + 0.7 * t)
        painter.save()
        painter.translate(w / 2.0, h / 2.0 + offset)
        painter.scale(scale, scale)
        painter.translate(-w / 2.0, -h / 2.0)
        painter.drawPixmap(0, 0, self._pixmap)
        painter.restore()

        accent = QColor(str(self._tokens.get("accent") or "#6c94f5"))
        if accent.isValid():
            fade = (1.0 - t) * 0.65
            if fade > 0.01:
                grad = QLinearGradient(0.0, 0.0, w, 0.0)
                grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
                grad.setColorAt(0.5, QColor(255, 255, 255, int(170 * fade)))
                grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(grad)
                painter.drawRect(QRectF(w * 0.08, 0.5, w * 0.84, 1.4))
        painter.end()


class OverlayDissolve(QWidget):
    """Click-through snapshot that settles an overlay downward and fades out."""

    def __init__(
        self,
        host: QWidget,
        pixmap: QPixmap,
        top_left: QPoint,
        tokens: dict[str, Any] | None = None,
        duration: int = 180,
    ) -> None:
        super().__init__(host)
        self._tokens = dict(tokens or {})
        self._pixmap = pixmap
        self._progress = 0.0
        self._running = True
        self.setObjectName("overlayDissolve")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setGeometry(top_left.x(), top_left.y(), pixmap.width(), pixmap.height())
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(max(80, int(duration)))
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_progress)
        self._anim.finished.connect(self._finish)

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
        if self._pixmap.isNull():
            self._finish()
            return
        self.show()
        self.raise_()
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
        scale = 1.0 - 0.04 * t
        offset = 12.0 * t
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(max(0.0, 1.0 - t))
        painter.save()
        painter.translate(w / 2.0, h / 2.0 + offset)
        painter.scale(scale, scale)
        painter.translate(-w / 2.0, -h / 2.0)
        painter.drawPixmap(0, 0, self._pixmap)
        painter.restore()
        accent = QColor(str(self._tokens.get("accent") or "#6c94f5"))
        if accent.isValid():
            fade = (1.0 - t) * 0.5
            if fade > 0.01:
                grad = QLinearGradient(0.0, 0.0, w, 0.0)
                grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
                grad.setColorAt(0.5, QColor(255, 255, 255, int(150 * fade)))
                grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(grad)
                painter.drawRect(QRectF(w * 0.08, 0.5, w * 0.84, 1.4))
        painter.end()
