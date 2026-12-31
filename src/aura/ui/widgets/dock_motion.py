"""Enter and exit choreography for side docks and the bottom panel.

A dock hides immediately so layout and visibility contracts stay unchanged;
a short-lived, click-through ghost of the pane then floats out over the
workplane, sliding toward its screen edge while scaling down and fading.
When a dock opens, the reveal tween supplies the slide and ``DockEnterSettle``
finishes the beat: a brief snapshot settle that scales the new pane into
place from its workplane-facing edge. The real widgets beneath stay flat and
readable once the transition settles.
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
    QPointF,
    QRectF,
    Qt,
    QVariantAnimation,
    QWidget,
)

_SIDES = {"left", "right", "top", "bottom"}
_OPPOSITE = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}


class DockExitGhost(QWidget):
    """A click-through snapshot that slides, scales and fades a closing dock."""

    def __init__(
        self,
        host: QWidget,
        pixmap: QPixmap,
        top_left: QPoint,
        side: str = "left",
        tokens: dict[str, Any] | None = None,
        duration: int = 190,
    ) -> None:
        super().__init__(host)
        self._host = host
        self._pixmap = pixmap
        self._side = side if side in _SIDES else "left"
        self._tokens = dict(tokens or {})
        self._progress = 0.0
        self._running = True
        self.setObjectName("dockExitGhost")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setGeometry(top_left.x(), top_left.y(), pixmap.width(), pixmap.height())

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(max(80, int(duration)))
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._anim.valueChanged.connect(self._on_progress)
        self._anim.finished.connect(self._finish)

    # -- introspection ------------------------------------------------------
    def side(self) -> str:
        return self._side

    def progress(self) -> float:
        return float(self._progress)

    def is_active(self) -> bool:
        return self._running

    def animation(self) -> QVariantAnimation:
        return self._anim

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        self.show()
        self.raise_()
        self._anim.start()

    def _on_progress(self, value: Any) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    def _finish(self) -> None:
        self._running = False
        self.hide()
        self.deleteLater()

    # -- painting -----------------------------------------------------------
    def _transform(self) -> tuple[QPointF, float, QPointF]:
        w, h = float(self.width()), float(self.height())
        t = self._progress
        slide = 16.0 * t
        scale = 1.0 - 0.05 * t
        if self._side == "left":
            anchor, delta = QPointF(0.0, h / 2.0), QPointF(-slide, 0.0)
        elif self._side == "right":
            anchor, delta = QPointF(w, h / 2.0), QPointF(slide, 0.0)
        elif self._side == "top":
            anchor, delta = QPointF(w / 2.0, 0.0), QPointF(0.0, -slide)
        else:
            anchor, delta = QPointF(w / 2.0, h), QPointF(0.0, slide)
        return anchor, scale, delta

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        t = max(0.0, min(1.0, self._progress))
        if self._pixmap.isNull() or t >= 0.999 or self.width() <= 0 or self.height() <= 0:
            return
        anchor, scale, delta = self._transform()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(max(0.0, 1.0 - 0.8 * t))
        painter.translate(anchor + delta)
        painter.scale(scale, scale)
        painter.translate(-anchor)
        painter.drawPixmap(0, 0, self._pixmap)

        accent = QColor(str(self._tokens.get("accent") or "#6c94f5"))
        if not accent.isValid():
            accent = QColor("#6c94f5")
        fade = max(0.0, 1.0 - t) * 0.55
        inner = _OPPOSITE[self._side]
        w, h = float(self.width()), float(self.height())
        if inner in {"left", "right"}:
            x = 0.0 if inner == "left" else w
            grad = QLinearGradient(x, 0.0, x + (18.0 if inner == "left" else -18.0), 0.0)
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(160 * fade)))
            grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            band = QRectF(0.0 if inner == "left" else w - 18.0, 0.0, 18.0, h)
            painter.drawRect(band)
        else:
            y = 0.0 if inner == "top" else h
            grad = QLinearGradient(0.0, y, 0.0, y + (18.0 if inner == "top" else -18.0))
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(160 * fade)))
            grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            band = QRectF(0.0, 0.0 if inner == "top" else h - 18.0, w, 18.0)
            painter.drawRect(band)
        painter.end()


class DockEnterSettle(QWidget):
    """Short-lived snapshot that settles a freshly opened dock into place."""

    def __init__(
        self,
        host: QWidget,
        side: str = "left",
        tokens: dict[str, Any] | None = None,
        duration: int = 180,
    ) -> None:
        super().__init__(host)
        self._host = host
        self._side = side if side in _SIDES else "left"
        self._tokens = dict(tokens or {})
        self._progress = 0.0
        self._running = True
        self._pixmap = QPixmap()
        self.setObjectName("dockEnterSettle")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        host.installEventFilter(self)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(max(80, int(duration)))
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_progress)
        self._anim.finished.connect(self._finish)
        self.follow_host()

    def side(self) -> str:
        return self._side

    def progress(self) -> float:
        return float(self._progress)

    def is_active(self) -> bool:
        return self._running

    def animation(self) -> QVariantAnimation:
        return self._anim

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

    def start(self) -> None:
        try:
            self._pixmap = self._host.grab()
        except RuntimeError:
            self._pixmap = QPixmap()
        if self._pixmap.isNull() or self.width() < 8 or self.height() < 8:
            self._finish()
            return
        self.follow_host()
        self.show()
        self._anim.start()

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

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
        inner = _OPPOSITE[self._side]
        offset = 10.0 * (1.0 - t)
        scale = 1.0 + 0.022 * (1.0 - t)
        if inner == "left":
            anchor, delta = QPointF(0.0, h / 2.0), QPointF(offset, 0.0)
        elif inner == "right":
            anchor, delta = QPointF(w, h / 2.0), QPointF(-offset, 0.0)
        elif inner == "top":
            anchor, delta = QPointF(w / 2.0, 0.0), QPointF(0.0, offset)
        else:
            anchor, delta = QPointF(w / 2.0, h), QPointF(0.0, -offset)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.translate(anchor + delta)
        painter.scale(scale, scale)
        painter.translate(-anchor)
        painter.drawPixmap(0, 0, self._pixmap)

        accent = QColor(str(self._tokens.get("accent") or "#6c94f5"))
        if not accent.isValid():
            accent = QColor("#6c94f5")
        fade = (1.0 - t) * 0.5
        if fade <= 0.01:
            painter.end()
            return
        if inner in {"left", "right"}:
            x = 0.0 if inner == "left" else w
            grad = QLinearGradient(x, 0.0, x + (22.0 if inner == "left" else -22.0), 0.0)
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(150 * fade)))
            grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            band = QRectF(0.0 if inner == "left" else w - 22.0, 0.0, 22.0, h)
            painter.drawRect(band)
        else:
            y = 0.0 if inner == "top" else h
            grad = QLinearGradient(0.0, y, 0.0, y + (22.0 if inner == "top" else -22.0))
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(150 * fade)))
            grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            band = QRectF(0.0, 0.0 if inner == "top" else h - 22.0, w, 22.0)
            painter.drawRect(band)
        painter.end()
