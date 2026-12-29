"""Animated brand mark for the menu bar.

Subclasses QLabel so the rest of the shell (and tests) keep treating the mark
as a label with a pixmap, while painting a slow aurora halo and orbiting arc
ring behind the logo.
"""
from __future__ import annotations

import math

from aura.ui.motion import decorative_update
from aura.ui.qt import (
    QBrush,
    QColor,
    QEasingCurve,
    QElapsedTimer,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPointF,
    QRadialGradient,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    QWidget,
    Signal,
)
from aura.ui.widgets.kali_mark import paint_kali_mark

MARK_SIZE = 24
MARK_CLEARANCE = 10
_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")


class GlowLogo(QLabel):
    """Menu-bar brand mark with a rotating aurora ring and pulsing halo."""

    clicked = Signal()

    def __init__(
        self,
        pixmap: QPixmap | None = None,
        tokens: dict | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("menuBrand")
        # The mark is square; the extra width is transparent clearance so the
        # first menu never tucks under the aurora ring.
        self.setFixedSize(MARK_SIZE + MARK_CLEARANCE, MARK_SIZE)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if pixmap is not None and not pixmap.isNull():
            self.setPixmap(pixmap)
        self._tokens = dict(tokens or {})
        self._animated = True
        self._hover = 0.0
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if self._animated and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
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
        self._animate_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        if decorative_update(self):
            self.update()

    def _aurora(self) -> tuple[str, str, str]:
        colors = self._tokens.get("aurora")
        if isinstance(colors, (list, tuple)) and len(colors) >= 3:
            return (str(colors[0]), str(colors[1]), str(colors[2]))
        return _DEFAULT_AURORA

    def _paint_backplate(self, painter: QPainter, cx: float, cy: float, side: float) -> None:
        """Lift a quiet keycap backplate behind the mark while hovered."""
        t = max(0.0, min(1.0, self._hover))
        if t <= 0.01:
            return
        plate = QRectF(1.0, cy - side / 2.0 + 1.5, side - 2.0, side - 3.0)
        radius = min(8.0, plate.height() / 2.4)
        plate_path = QPainterPath()
        plate_path.addRoundedRect(plate, radius, radius)
        face = QLinearGradient(plate.topLeft(), plate.bottomLeft())
        face.setColorAt(0.0, QColor(255, 255, 255, int(58 * t)))
        face.setColorAt(0.55, QColor(255, 255, 255, int(20 * t)))
        face.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(face))
        painter.drawPath(plate_path)
        lip = QLinearGradient(plate.left(), 0.0, plate.right(), 0.0)
        lip.setColorAt(0.0, QColor(255, 255, 255, 0))
        lip.setColorAt(0.4, QColor(255, 255, 255, int(132 * t)))
        lip.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(plate.left() + 2.5, plate.top(), plate.width() - 5.0, 1.2), lip)
        accent = QColor(str(self._tokens.get("accent") or "#8b5cf6"))
        accent.setAlpha(int(96 * t))
        rim = QPainterPath()
        rim.addRoundedRect(plate.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(accent, 1.0))
        painter.drawPath(rim)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        side = min(w, h)
        cx, cy = side / 2.0, h / 2.0
        aurora = self._aurora()
        self._paint_backplate(painter, cx, cy, side)

        pulse = 0.5 + 0.5 * math.sin(self._phase * 1.5)
        halo = QRadialGradient(QPointF(cx, cy), side * 0.62)
        center = QColor(aurora[1])
        center.setAlphaF(0.28 + 0.14 * pulse + 0.22 * self._hover)
        edge = QColor(aurora[0])
        edge.setAlphaF(0.0)
        halo.setColorAt(0.0, center)
        halo.setColorAt(1.0, edge)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(cx, cy), side * 0.62, side * 0.62)

        ring = QRectF(1.5, 1.5, side - 3.0, side - 3.0)
        start = int((-(self._phase * 70.0) % 360.0) * 16)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        rim = QColor(aurora[2])
        rim.setAlphaF(0.55 + 0.35 * self._hover)
        painter.setPen(QPen(rim, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(ring, start, int(104 * 16))
        tail = QColor(aurora[0])
        tail.setAlphaF(0.45 + 0.35 * self._hover)
        painter.setPen(QPen(tail, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(ring, start + 180 * 16, int(72 * 16))
        painter.end()
        super().paintEvent(event)
        if self.hasFocus():
            focus = QPainter(self)
            focus.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            accent = QColor(str(self._tokens.get("accent_soft") or self._tokens.get("accent") or "#8b5cf6"))
            accent.setAlpha(220)
            focus.setBrush(Qt.BrushStyle.NoBrush)
            focus.setPen(QPen(accent, 1.4))
            focus.drawRoundedRect(QRectF(0.8, 0.8, side - 1.6, side - 1.6), 8.0, 8.0)
            focus.end()


class HoloMark(QWidget):
    """Animated extruded glass badge used by the agent welcome surface.

    The mark is a small physical object: a rounded glass cube with visible
    thickness, a moving specular sweep, an orbit ring and a soft ground
    shadow. It keeps the same "K" identity as the flat label it replaces.
    """

    def __init__(
        self,
        tokens: dict | None = None,
        size: int = 64,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._tokens = dict(tokens or {})
        self._size = int(size)
        self._animated = True
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if self._animated and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        if decorative_update(self):
            self.update()

    def _aurora(self) -> tuple[str, str, str]:
        colors = self._tokens.get("aurora")
        if isinstance(colors, (list, tuple)) and len(colors) >= 3:
            return (str(colors[0]), str(colors[1]), str(colors[2]))
        return _DEFAULT_AURORA

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        aurora = self._aurora()
        phase = self._phase
        pulse = 0.5 + 0.5 * math.sin(phase * 1.25)

        halo = QRadialGradient(QPointF(cx, cy), w * 0.54)
        hc = QColor(aurora[1])
        hc.setAlphaF(0.26 + 0.10 * pulse)
        hm = QColor(aurora[0])
        hm.setAlphaF(0.12 + 0.05 * pulse)
        he = QColor(aurora[2])
        he.setAlphaF(0.0)
        halo.setColorAt(0.0, hc)
        halo.setColorAt(0.55, hm)
        halo.setColorAt(1.0, he)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(cx, cy), w * 0.54, w * 0.54)

        body = w * 0.68
        # Orbit ring drifts behind the badge.
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(-16.0 + 5.0 * math.sin(phase * 0.45))
        orbit = QRectF(-body * 0.88, -body * 0.30, body * 1.76, body * 0.60)
        ring = QColor(aurora[2])
        ring.setAlphaF(0.5)
        painter.setPen(QPen(ring, max(1.0, w * 0.014)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(orbit)
        moon_angle = phase * 0.75
        moon = QColor("#ffffff")
        moon.setAlphaF(0.92)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(moon)
        painter.drawEllipse(
            QPointF(math.cos(moon_angle) * body * 0.88, math.sin(moon_angle) * body * 0.30),
            max(1.6, w * 0.026),
            max(1.6, w * 0.026),
        )
        painter.restore()

        shadow = QRadialGradient(QPointF(cx, cy + body * 0.60), body * 0.62)
        shadow.setColorAt(0.0, QColor(0, 0, 0, 96))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow)
        painter.drawEllipse(QPointF(cx, cy + body * 0.60), body * 0.56, body * 0.16)

        bob = math.sin(phase * 0.9) * w * 0.015
        box = QRectF(cx - body / 2.0, cy - body / 2.0 + bob, body, body)
        paint_kali_mark(painter, box, self._tokens, tile=True, phase=phase)
        painter.end()


class CrystalMark(QWidget):
    """Splash emblem: the KALI prism-K mark inside a living aura.

    Wraps the mark in a breathing aurora halo, a tilted orbit ring, a ground
    shadow and a slow bob with a glint sweep so the splash reads as a lit
    product mark instead of a flat glyph. Honours reduced motion by holding
    the rest pose.
    """

    def __init__(
        self,
        tokens: dict | None = None,
        size: int = 80,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._tokens = dict(tokens or {})
        self._animated = True
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if self._animated and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        if decorative_update(self):
            self.update()

    def _aurora(self) -> tuple[str, str, str]:
        colors = self._tokens.get("aurora")
        if isinstance(colors, (list, tuple)) and len(colors) >= 3:
            return (str(colors[0]), str(colors[1]), str(colors[2]))
        return _DEFAULT_AURORA

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        side = min(w, h)
        phase = self._phase if self._animated else 0.0
        aurora = self._aurora()
        pulse = 0.5 + 0.5 * math.sin(phase * 1.35)

        halo = QRadialGradient(QPointF(cx, cy), side * 0.62)
        hc = QColor(aurora[1])
        hc.setAlphaF(0.30 + 0.12 * pulse)
        hm = QColor(aurora[0])
        hm.setAlphaF(0.14 + 0.06 * pulse)
        he = QColor(aurora[2])
        he.setAlphaF(0.0)
        halo.setColorAt(0.0, hc)
        halo.setColorAt(0.55, hm)
        halo.setColorAt(1.0, he)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(QPointF(cx, cy), side * 0.62, side * 0.62)

        painter.save()
        painter.translate(cx, cy + side * 0.04)
        painter.rotate(-16.0 + 6.0 * math.sin(phase * 0.5))
        ring = QColor(aurora[2])
        ring.setAlphaF(0.52)
        painter.setPen(QPen(ring, 1.1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(-side * 0.50, -side * 0.16, side * 1.0, side * 0.32))
        moon = QColor("#ffffff")
        moon.setAlphaF(0.92)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(moon)
        orbit = phase * 0.85
        painter.drawEllipse(
            QPointF(math.cos(orbit) * side * 0.50, math.sin(orbit) * side * 0.16),
            max(1.4, side * 0.024),
            max(1.4, side * 0.024),
        )
        painter.restore()

        body = side * 0.70
        bob = math.sin(phase * 0.9) * side * 0.018
        paint_kali_mark(
            painter,
            QRectF(cx - body / 2.0, cy - body / 2.0 + bob, body, body),
            self._tokens,
            tile=True,
            phase=phase,
        )
        painter.end()
