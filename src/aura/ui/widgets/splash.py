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
        muted = str(self._tokens.get("text_muted") or "#989aa3")
        self._subtitle.setStyleSheet(
            f"color: {muted}; font-size: 9.5pt; background: transparent; border: none;"
        )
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

    def dismiss(self) -> None:
        """Fade the splash out and close it (instant under reduced motion)."""
        if self._dismissing:
            return
        self._dismissing = True
        self._timer.stop()
        if not self._animated:
            self.close()
            return
        fade = QVariantAnimation(self)
        fade.setDuration(220)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        fade.valueChanged.connect(lambda value: self.setWindowOpacity(float(value)))
        fade.finished.connect(self.close)
        self._fade = fade
        fade.start()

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
        painter.end()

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
