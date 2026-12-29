"""Painted 3D send orb for the agent composer.

A round glass sphere with a slow halo pulse while armed, a radial highlight,
inner shade, specular rim, hover lift and press sink. The icon stays driven by
the caller's ``setIcon``; reduced motion freezes the halo at its rest frame.
"""
from __future__ import annotations

import math
import time

from aura.ui.motion import decorative_update
from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPointF,
    QPushButton,
    QRadialGradient,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.sidebar_3d import is_light_tokens, qcolor, with_alpha


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


class DepthSendButton(QPushButton):
    """Circular glass send orb with a breathing halo."""

    def __init__(self, parent=None, tokens: dict | None = None, size: int = 32) -> None:
        super().__init__(parent)
        self.setObjectName("kali-btn-send")
        self.setAccessibleName("Send message")
        self.setAccessibleDescription("Send the current prompt to the agent")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(size, size)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._tokens = dict(tokens or {})
        self._animated = True
        self._hover = 0.0
        self._phase = 0.0
        self._pulse = 0.0
        self._started = time.monotonic()
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover)
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._tick)
        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setDuration(420)
        self._pulse_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pulse_anim.setStartValue(0.02)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.valueChanged.connect(self._on_pulse)
        self._pulse_anim.finished.connect(self._clear_pulse)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if not self._animated:
            self._pulse_anim.stop()
            self._pulse = 0.0
        if self._animated and self.isVisible() and self.isEnabled():
            self._started = time.monotonic()
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def _on_hover(self, value) -> None:
        self._hover = max(0.0, min(1.0, float(value)))
        self.update()

    def pulse(self) -> None:
        """Release a quick expanding ring when a message is sent."""
        if not self._animated:
            return
        self._pulse_anim.stop()
        self._pulse = 0.02
        self.update()
        self._pulse_anim.start()

    def set_pulse(self, value: float) -> None:
        self._pulse = max(0.0, min(1.0, float(value)))
        self.update()

    def pulse_progress(self) -> float:
        return float(self._pulse)

    def is_pulsing(self) -> bool:
        return self._pulse > 0.01

    def _on_pulse(self, value) -> None:
        self._pulse = max(0.0, min(1.0, float(value)))
        self.update()

    def _clear_pulse(self) -> None:
        self._pulse = 0.0
        self.update()

    def _tick(self) -> None:
        self._phase = time.monotonic() - self._started
        if decorative_update(self):
            self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated and self.isEnabled():
            self._started = time.monotonic()
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().changeEvent(event)
        if event.type() == event.Type.EnabledChange:
            if self.isEnabled() and self._animated and self.isVisible():
                self._started = time.monotonic()
                self._timer.start()
            elif not self.isEnabled():
                self._timer.stop()
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().enterEvent(event)
        if self._animated:
            self._hover_anim.stop()
            self._hover_anim.setStartValue(self._hover)
            self._hover_anim.setEndValue(1.0)
            self._hover_anim.start()
        else:
            self._hover = 1.0
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().leaveEvent(event)
        if self._animated:
            self._hover_anim.stop()
            self._hover_anim.setStartValue(self._hover)
            self._hover_anim.setEndValue(0.0)
            self._hover_anim.start()
        else:
            self._hover = 0.0
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(32, 32)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = self._tokens or active_tokens()
        enabled = self.isEnabled()
        hover = self._hover if enabled else 0.0
        pressed = self.isDown() and enabled
        accent = qcolor(tokens.get("accent"), "#7c6cff")
        accent_soft = qcolor(tokens.get("accent_soft"), accent)
        accent_strong = qcolor(tokens.get("accent_strong"), accent.darker(120))
        surface = qcolor(tokens.get("surface"), "#191a1f")
        light = is_light_tokens(tokens)
        w, h = float(self.width()), float(self.height())
        cx = w / 2.0
        cy = h / 2.0 - (1.2 * hover - (1.6 if pressed else 0.0))
        radius = min(w, h) / 2.0 - 3.0

        if enabled:
            pulse = 0.5 + 0.5 * math.sin(self._phase * 2.1) if self._animated else 0.6
            halo_radius = radius + 5.5 + 1.5 * hover
            halo = QRadialGradient(QPointF(cx, cy), halo_radius)
            core = QColor(accent)
            core.setAlphaF((0.18 + 0.10 * pulse) * (0.7 + 0.5 * hover))
            edge = QColor(accent)
            edge.setAlphaF(0.0)
            halo.setColorAt(0.0, core)
            halo.setColorAt(1.0, edge)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(cx, cy), halo_radius, halo_radius)

        if self._pulse > 0.01 and enabled:
            ring_radius = radius + 4.0 + 13.0 * self._pulse
            ring = QColor(accent_soft)
            ring.setAlphaF(max(0.0, (1.0 - self._pulse)) * 0.6)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ring, 2.6 - 1.4 * self._pulse))
            painter.drawEllipse(QPointF(cx, cy), ring_radius, ring_radius)

        shadow = QColor(0, 0, 0, 46 if light else 96)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow)
        painter.drawEllipse(QRectF(cx - radius * 0.84, cy + radius - 1.0, radius * 1.68, radius * 0.72))

        body = QPainterPath()
        body.addEllipse(QPointF(cx, cy), radius, radius)
        if not enabled:
            fill = QLinearGradient(QPointF(cx, cy - radius), QPointF(cx, cy + radius))
            fill.setColorAt(0.0, surface.lighter(130))
            fill.setColorAt(1.0, surface.darker(112))
        else:
            fill = QRadialGradient(QPointF(cx - radius * 0.36, cy - radius * 0.42), radius * 1.65)
            fill.setColorAt(0.0, _mix(accent_soft, QColor("#ffffff"), 0.26))
            fill.setColorAt(0.42, accent)
            fill.setColorAt(1.0, accent_strong)
        painter.setBrush(fill)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(body)

        painter.save()
        painter.setClipPath(body)
        shade = QLinearGradient(QPointF(cx, cy), QPointF(cx, cy + radius))
        shade.setColorAt(0.0, QColor(0, 0, 0, 0))
        shade.setColorAt(1.0, QColor(0, 0, 0, 66 if enabled else 30))
        painter.fillRect(QRectF(cx - radius, cy, radius * 2.0, radius), shade)
        gloss = QRadialGradient(QPointF(cx - radius * 0.3, cy - radius * 0.55), radius * 0.85)
        gloss.setColorAt(0.0, QColor(255, 255, 255, 104 if enabled else 28))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(gloss)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx - radius * 0.3, cy - radius * 0.55), radius * 0.85, radius * 0.85)
        painter.restore()

        rim_color = QColor("#ffffff") if enabled else qcolor(tokens.get("border"), "#3a3d4a")
        rim_alpha = (0.34 + 0.34 * hover) if enabled else 0.5
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(with_alpha(rim_color, rim_alpha), 1.0 + 0.4 * hover))
        painter.drawPath(body)

        if self.hasFocus():
            focus = accent_soft if not light else accent
            painter.setPen(QPen(with_alpha(focus, 0.9), 1.4))
            painter.drawEllipse(QPointF(cx, cy), radius + 1.5, radius + 1.5)

        icon = self.icon()
        if not icon.isNull():
            size = 18
            pixmap = icon.pixmap(QSize(size, size))
            if not pixmap.isNull():
                if enabled:
                    luma = 0.299 * accent.red() + 0.587 * accent.green() + 0.114 * accent.blue()
                    glyph = QColor("#0b0b12") if luma > 172 else QColor("#ffffff")
                else:
                    glyph = qcolor(tokens.get("text_faint"), "#8b8e96")
                tinted = QPixmap(pixmap.size())
                tinted.fill(Qt.GlobalColor.transparent)
                tint_painter = QPainter(tinted)
                tint_painter.drawPixmap(0, 0, pixmap)
                tint_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                tint_painter.fillRect(tinted.rect(), glyph)
                tint_painter.end()
                painter.drawPixmap(
                    QRect(int(round(cx - size / 2.0)), int(round(cy - size / 2.0)), size, size),
                    tinted,
                )
        painter.end()
