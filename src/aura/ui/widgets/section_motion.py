"""Collapse ghost for collapsible sidebar sections."""

from __future__ import annotations

from aura.ui.qt import (
    QEasingCurve,
    QPainter,
    QPoint,
    QRect,
    QRectF,
    Qt,
    QVariantAnimation,
    QWidget,
)


class SectionCollapseGhost(QWidget):
    """Snapshot that shrinks away as a sidebar section folds."""

    def __init__(self, host: QWidget, pixmap, rect) -> None:
        super().__init__(host)
        self._pixmap = pixmap
        self._t = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setGeometry(rect)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_progress)
        self._anim.finished.connect(self.deleteLater)

    def _on_progress(self, value) -> None:
        self._t = float(value)
        self.update()

    def start(self) -> None:
        self.show()
        self.raise_()
        self._anim.start()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._pixmap.isNull():
            return
        t = max(0.0, min(1.0, self._t))
        w, h = float(self.width()), float(self.height())
        visible = h * (1.0 - t)
        if visible <= 0.5 or w <= 0.5:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(max(0.0, 1.0 - 0.9 * t))
        painter.setClipRect(QRectF(0.0, 0.0, w, visible))
        painter.drawPixmap(
            QRectF(0.0, -5.0 * t, w, h), self._pixmap, QRectF(self._pixmap.rect())
        )
        painter.end()


def play_collapse_ghost(host: QWidget | None, child: QWidget | None) -> SectionCollapseGhost | None:
    """Snapshot ``child`` inside ``host`` and fold it away; returns the ghost."""
    from aura.ui.motion import motion_allowed

    if host is None or child is None or not motion_allowed():
        return None
    if not child.isVisible():
        return None
    pixmap = child.grab()
    if pixmap.isNull():
        return None
    origin = child.mapTo(host, QPoint(0, 0))
    ghost = SectionCollapseGhost(
        host, pixmap, QRect(origin.x(), origin.y(), child.width(), child.height())
    )
    ghost.start()
    return ghost
