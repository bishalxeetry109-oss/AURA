"""Depth-of-field veil shown behind floating palettes.

Darkens the workbench with a radial falloff — lighter where the palette
hovers — so the floating surface reads as closer to the viewer. Fades in and
out with the palette; instant under reduced motion.
"""
from __future__ import annotations

from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QPainter,
    QPointF,
    QRadialGradient,
    Qt,
    QVariantAnimation,
    QWidget,
)


class DepthScrim(QWidget):
    """Click-through veil over the main window while a modal palette is open."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("depthScrim")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._level = 0.0
        self._target = 0.0
        self._animated = True
        self._anim = QVariantAnimation(self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_value)
        self._anim.finished.connect(self._on_finished)
        self.hide()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)

    def show_over(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            self.setGeometry(parent.rect())
        self.show()
        self.raise_()
        self._animate_to(1.0, 170)

    def close_scrim(self) -> None:
        if self.isHidden():
            return
        self._animate_to(0.0, 140)

    def _animate_to(self, target: float, duration: int) -> None:
        self._target = float(target)
        self._anim.stop()
        if not self._animated:
            self._level = max(0.0, min(1.0, float(target)))
            self.update()
            if self._level <= 0.0:
                self.hide()
            return
        self._anim.setDuration(duration)
        self._anim.setStartValue(self._level)
        self._anim.setEndValue(float(target))
        self._anim.start()

    def _on_value(self, value) -> None:
        self._level = max(0.0, min(1.0, float(value)))
        if self._level <= 0.001 and self._target <= 0.0:
            self.hide()
        self.update()

    def _on_finished(self) -> None:
        if self._target <= 0.0:
            self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._level <= 0.0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        grad = QRadialGradient(QPointF(w * 0.5, h * 0.3), max(w, h) * 0.85)
        grad.setColorAt(0.0, QColor(4, 7, 18, int(40 * self._level)))
        grad.setColorAt(0.5, QColor(4, 7, 18, int(82 * self._level)))
        grad.setColorAt(1.0, QColor(4, 7, 18, int(150 * self._level)))
        painter.fillRect(self.rect(), grad)
        painter.end()
