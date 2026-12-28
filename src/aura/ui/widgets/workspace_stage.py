"""Depth-push workspace stage for choreographed page transitions.

The workbench's full-page views (editor, models, history, architecture map,
settings) used to swap instantly or with a flat fade. This module makes the
swap feel architectural: the outgoing page recedes into the room (shrinking,
dimming and lifting) while the incoming page advances toward the viewer and
settles, with one accent light pass across the top rim.

The real pages stay untouched underneath: a click-through snapshot overlay
paints the transition for a few hundred milliseconds, then hides. Reduced
motion and Zen mode skip the overlay entirely.
"""

from __future__ import annotations

import time
from typing import Any

from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QLinearGradient,
    QPainter,
    QPixmap,
    QPointF,
    QRadialGradient,
    QRectF,
    QStackedWidget,
    Qt,
    QTimer,
    QVariantAnimation,
    QWidget,
)
from aura.ui.theme.tokens import active_tokens

TRANSITION_MS = 420
_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _ease_out(value: float) -> float:
    t = _clamp01(value)
    return 1.0 - (1.0 - t) ** 3


def _ease_in(value: float) -> float:
    t = _clamp01(value)
    return t * t


def _tokens_or_active(tokens: dict[str, Any] | None) -> dict[str, Any]:
    if tokens:
        return tokens
    try:
        return active_tokens()
    except Exception:
        return {}


class DepthPageOverlay(QWidget):
    """Click-through compositor for one depth-push page transition."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._outgoing = QPixmap()
        self._incoming = QPixmap()
        self._progress = 1.0
        self._tokens: dict[str, Any] = {}
        self._started = 0.0
        self.hide()

    # -- state ----------------------------------------------------------
    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def is_active(self) -> bool:
        return not self.isHidden() and self._progress < 1.0

    def progress(self) -> float:
        return float(self._progress)

    def begin(self, outgoing: QPixmap, incoming: QPixmap) -> None:
        self._outgoing = outgoing
        self._incoming = incoming
        self._progress = 0.0
        self._started = time.monotonic()
        if self.parentWidget() is not None:
            self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.update()

    def finish(self) -> None:
        self._progress = 1.0
        self._outgoing = QPixmap()
        self._incoming = QPixmap()
        self.hide()

    def set_progress(self, value: Any) -> None:
        self._progress = _clamp01(float(value))
        self.update()

    def set_frame(self, progress: float, tokens: dict[str, Any] | None = None) -> None:
        """Set one exact frame for tests and reduced-motion stills."""
        if tokens is not None:
            self._tokens = dict(tokens)
        self._progress = _clamp01(progress)
        self.update()

    # -- painting -------------------------------------------------------
    def _palette(self) -> tuple[QColor, QColor, QColor]:
        tokens = _tokens_or_active(self._tokens)
        bg = QColor(str(tokens.get("bg") or "#0d1018"))
        if not bg.isValid():
            bg = QColor("#0d1018")
        accent = QColor(str(tokens.get("accent") or "#6c94f5"))
        if not accent.isValid():
            accent = QColor("#6c94f5")
        aurora = tokens.get("aurora")
        glow = QColor(str(aurora[1] if isinstance(aurora, (list, tuple)) and len(aurora) > 1 else accent.name()))
        if not glow.isValid():
            glow = accent
        return bg, accent, glow

    def _draw_page(
        self,
        painter: QPainter,
        pixmap: QPixmap,
        rect: QRectF,
        *,
        scale: float,
        shift_y: float,
        opacity: float,
    ) -> None:
        if pixmap.isNull() or opacity <= 0.0:
            return
        painter.save()
        painter.setOpacity(_clamp01(opacity))
        center = rect.center()
        painter.translate(center.x(), center.y() + shift_y)
        painter.scale(scale, scale)
        painter.translate(-center.x(), -center.y())
        painter.drawPixmap(rect, pixmap, QRectF(pixmap.rect()))
        painter.restore()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._progress >= 1.0 or self.width() <= 0 or self.height() <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect())
        t = _clamp01(self._progress)
        bg, accent, glow = self._palette()

        # The room behind both pages: a deep base with a quiet accent bloom so
        # the two planes feel separated by atmosphere rather than a flat fade.
        painter.fillRect(rect, bg)
        bloom = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.62)
        bloom.setColorAt(0.0, QColor(glow.red(), glow.green(), glow.blue(), 42))
        bloom.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), 14))
        bloom.setColorAt(1.0, QColor(bg.red(), bg.green(), bg.blue(), 0))
        painter.fillRect(rect, bloom)

        incoming = _ease_out(_clamp01((t - 0.06) / 0.94))
        outgoing = _ease_in(t)
        self._draw_page(
            painter,
            self._incoming,
            rect,
            scale=1.055 - 0.055 * incoming,
            shift_y=10.0 * (1.0 - incoming),
            opacity=incoming,
        )
        self._draw_page(
            painter,
            self._outgoing,
            rect,
            scale=1.0 - 0.060 * outgoing,
            shift_y=-9.0 * outgoing,
            opacity=1.0 - outgoing,
        )

        # One accent specular pass across the receiving plane's top rim.
        band = max(140.0, rect.width() * 0.22)
        x = rect.left() - band + (rect.width() + band * 2.0) * _ease_out(t)
        grad = QLinearGradient(QPointF(x - band / 2.0, 0.0), QPointF(x + band / 2.0, 0.0))
        grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        grad.setColorAt(0.5, QColor(accent.red(), accent.green(), accent.blue(), 168))
        grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 1.6), grad)
        painter.end()


class WorkspaceStage(QStackedWidget):
    """QStackedWidget that choreographs page swaps as a 3D depth push."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._overlay = DepthPageOverlay(self)
        self._overlay.set_tokens(active_tokens())
        self._motion_enabled = True
        self._animation: QVariantAnimation | None = None
        self._token = 0
        self._transitioning = False

    # -- public API -----------------------------------------------------
    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._overlay.set_tokens(tokens)

    def set_motion_enabled(self, enabled: bool) -> None:
        self._motion_enabled = bool(enabled)
        if not self._motion_enabled:
            self.cancel_transition()

    def motion_enabled(self) -> bool:
        return bool(self._motion_enabled)

    def is_transitioning(self) -> bool:
        return bool(self._transitioning)

    def overlay(self) -> DepthPageOverlay:
        return self._overlay

    # -- switching ------------------------------------------------------
    def setCurrentWidget(self, widget: QWidget) -> None:  # noqa: N802 (Qt API)
        index = self.indexOf(widget)
        if index >= 0:
            self.setCurrentIndex(index)

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 (Qt API)
        target = int(index)
        if target == self.currentIndex() or target < 0 or target >= self.count():
            self.cancel_transition()
            super().setCurrentIndex(target)
            return
        if not self._should_animate():
            self.cancel_transition()
            super().setCurrentIndex(target)
            return
        outgoing = self._grab_current()
        self.cancel_transition()
        super().setCurrentIndex(target)
        self._token += 1
        token = self._token
        QTimer.singleShot(0, self, lambda: self._begin_transition(token, outgoing))

    def _should_animate(self) -> bool:
        return (
            self._motion_enabled
            and self.isVisible()
            and self.currentIndex() >= 0
            and self.width() >= 160
            and self.height() >= 120
        )

    def _grab_current(self) -> QPixmap:
        page = self.currentWidget()
        if page is None or page.width() <= 0 or page.height() <= 0:
            return QPixmap()
        return page.grab()

    def _begin_transition(self, token: int, outgoing: QPixmap) -> None:
        if token != self._token or not self._motion_enabled or not self.isVisible():
            return
        incoming = self._grab_current()
        if outgoing.isNull() or incoming.isNull():
            return
        self._overlay.setGeometry(self.rect())
        self._overlay.begin(outgoing, incoming)
        animation = QVariantAnimation(self)
        animation.setDuration(TRANSITION_MS)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.valueChanged.connect(self._overlay.set_progress)
        animation.finished.connect(self._finish_transition)
        self._animation = animation
        self._transitioning = True
        animation.start()

    def _finish_transition(self) -> None:
        self._transitioning = False
        self._animation = None
        self._overlay.finish()

    def cancel_transition(self) -> None:
        self._token += 1
        self._transitioning = False
        animation = self._animation
        self._animation = None
        if animation is not None:
            try:
                animation.stop()
            except RuntimeError:
                pass
        self._overlay.finish()

    # -- Qt events ------------------------------------------------------
    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._overlay.setGeometry(self.rect())
        if self._transitioning:
            self._overlay.raise_()
