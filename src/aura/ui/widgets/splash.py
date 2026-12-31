"""Animated 3D splash screen shown while the KALI workbench boots.

A frameless, translucent card painted with the same ambient room as the main
window (aurora glows, floor lattice and floating glass panes), carrying the
extruded HoloMark, gradient product name and a travelling loading beam. The
animation runs at ~30 fps while visible, honours reduced motion by painting a
single static frame, and fades out when dismissed.
"""
from __future__ import annotations

import math
import time

from aura.ui.qt import (
    QApplication,
    QBrush,
    QColor,
    QEasingCurve,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.ambient_backdrop import paint_ambient
from aura.ui.widgets.brand_mark import CrystalMark
from aura.ui.widgets.premium_pages import GradientTextLabel

SPLASH_WIDTH = 560
SPLASH_HEIGHT = 360
CORNER_RADIUS = 22.0
HANDOFF_MS = 360


class SplashScreen(QWidget):
    """Branded 3D launch card."""

    def __init__(
        self,
        theme: str = "aurora",
        animated: bool = True,
        depth_scale: float = 1.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.SplashScreen
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setObjectName("kaliSplash")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(SPLASH_WIDTH, SPLASH_HEIGHT)
        self._theme = str(theme or "aurora")
        self._tokens = tokens_for(self._theme)
        self._animated = bool(animated)
        self._depth_scale = max(0.4, min(1.6, float(depth_scale)))
        self._phase = 0.0
        self._started = time.monotonic()
        self._dismissing = False
        self._handoff = 0.0
        self._fade: QVariantAnimation | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 42, 32, 44)
        layout.setSpacing(8)
        layout.addStretch(1)
        self._mark = CrystalMark(self._tokens, size=84, parent=self)
        self._mark.set_animated(self._animated)
        layout.addWidget(self._mark, 0, Qt.AlignmentFlag.AlignHCenter)
        self._title = GradientTextLabel(
            "KALI IDE",
            self._tokens,
            pixel_size=34,
            align=Qt.AlignmentFlag.AlignHCenter,
            parent=self,
        )
        layout.addWidget(self._title, 0, Qt.AlignmentFlag.AlignHCenter)
        self._subtitle = QLabel("Local-first autonomous AI coding environment", self)
        self._subtitle.setObjectName("splashSubtitle")
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._subtitle)
        layout.addStretch(1)
        for child in (self._mark, self._title, self._subtitle):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def _tick(self) -> None:
        self._phase = time.monotonic() - self._started
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)
        if self._animated:
            self._started = time.monotonic()
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def handoff_progress(self) -> float:
        """Progress of the orbit-ring handoff that dissolves the splash."""
        return float(self._handoff)

    def dismiss(self) -> None:
        """Expand the orbit ring and fade the splash out (instant under reduced motion)."""
        if self._dismissing:
            return
        self._dismissing = True
        self._timer.stop()
        if not self._animated:
            self.close()
            return
        handoff = QVariantAnimation(self)
        handoff.setDuration(HANDOFF_MS)
        handoff.setStartValue(0.0)
        handoff.setEndValue(1.0)
        handoff.setEasingCurve(QEasingCurve.Type.OutCubic)
        handoff.valueChanged.connect(self._on_handoff_value)
        handoff.finished.connect(self.close)
        self._fade = handoff
        handoff.start()

    def _on_handoff_value(self, value) -> None:
        self._handoff = max(0.0, min(1.0, float(value)))
        self.setWindowOpacity(max(0.0, 1.0 - self._handoff * 1.15))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        card = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        clip = QPainterPath()
        clip.addRoundedRect(card, CORNER_RADIUS, CORNER_RADIUS)
        painter.save()
        painter.setClipPath(clip)
        phase = self._phase if self._animated else None
        paint_ambient(
            painter,
            self.rect(),
            self._theme,
            phase=phase,
            parallax=(math.sin(self._phase * 0.35) * 0.25, 0.0) if self._animated else (0.0, 0.0),
            intensity=self._depth_scale,
        )
        painter.restore()

        accent = QColor(str(self._tokens.get("accent_soft") or self._tokens.get("accent") or "#8aabf9"))
        # Outer rim + top specular hairline.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        painter.drawRoundedRect(card, CORNER_RADIUS, CORNER_RADIUS)
        lip = QLinearGradient(QPointF(card.left(), 0.0), QPointF(card.right(), 0.0))
        lip.setColorAt(0.0, QColor(255, 255, 255, 0))
        lip.setColorAt(0.5, QColor(255, 255, 255, 92))
        lip.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(lip, 1.2))
        painter.drawLine(
            QPointF(card.left() + CORNER_RADIUS, card.top() + 1.0),
            QPointF(card.right() - CORNER_RADIUS, card.top() + 1.0),
        )

        self._paint_beam(painter, accent)
        self._paint_handoff(painter)
        painter.end()

    def _paint_handoff(self, painter: QPainter) -> None:
        """Bloom the logo's orbit ring outward as the splash hands off."""
        t = self._handoff
        if t <= 0.0:
            return
        mark = self._mark
        center = QPointF(mark.mapTo(self, mark.rect().center()))
        aurora = self._tokens.get("aurora")
        if isinstance(aurora, (list, tuple)) and len(aurora) >= 3:
            colors = (str(aurora[0]), str(aurora[1]), str(aurora[2]))
        else:
            colors = ("#4d6bff", "#8b5cf6", "#22d3ee")
        reach = math.hypot(self.width(), self.height()) * 1.05
        start = float(min(mark.width(), mark.height())) * 0.52
        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for delay, strength in ((0.0, 1.0), (0.18, 0.6)):
            local = max(0.0, (t - delay) / max(0.01, 1.0 - delay))
            if local <= 0.0:
                continue
            radius = start + (reach - start) * local
            alpha = int(170 * strength * (1.0 - local) ** 1.4)
            if alpha <= 2:
                continue
            grad = QLinearGradient(
                center.x() - radius,
                center.y() - radius,
                center.x() + radius,
                center.y() + radius,
            )
            grad.setColorAt(0.0, QColor(colors[2]))
            grad.setColorAt(0.5, QColor(255, 255, 255))
            grad.setColorAt(1.0, QColor(colors[1]))
            painter.setPen(QPen(QBrush(grad), max(1.0, 2.6 * (1.0 - 0.6 * local))))
            painter.save()
            painter.translate(center)
            painter.rotate(-22.0)
            painter.drawEllipse(QPointF(0.0, 0.0), radius * 1.08, radius * 0.42)
            painter.restore()
        painter.restore()

    def _paint_beam(self, painter: QPainter, accent: QColor) -> None:
        left = self.width() * 0.5 - 96.0
        right = self.width() * 0.5 + 96.0
        y = self.height() - 26.0
        track = QLinearGradient(left, 0.0, right, 0.0)
        track.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        track.setColorAt(0.5, QColor(accent.red(), accent.green(), accent.blue(), 60))
        track.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setPen(QPen(track, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(left, y), QPointF(right, y))

        travel = (self._phase * 0.55) % 1.0 if self._animated else 0.5
        head = left + (right - left) * travel
        span = 34.0
        beam = QLinearGradient(head - span, 0.0, head + span, 0.0)
        core = QColor(255, 255, 255, 200)
        clear = QColor(255, 255, 255, 0)
        beam.setColorAt(0.0, clear)
        beam.setColorAt(0.5, core)
        beam.setColorAt(1.0, clear)
        painter.setPen(QPen(beam, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(
            QPointF(max(left, head - span), y),
            QPointF(min(right, head + span), y),
        )
