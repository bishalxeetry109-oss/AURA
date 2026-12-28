"""Animated brand mark for the menu bar.

Subclasses QLabel so the rest of the shell (and tests) keep treating the mark
as a label with a pixmap, while painting a slow aurora halo and orbiting arc
ring behind the logo.
"""
from __future__ import annotations

import math

from aura.ui.qt import (
    QBrush,
    QColor,
    QElapsedTimer,
    QFont,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPointF,
    QPolygonF,
    QRadialGradient,
    QRectF,
    Qt,
    QTimer,
    QWidget,
)
from aura.ui.widgets.art_assets import CRYSTAL_PRISM, art_pixmap, paint_centered_pixmap

MARK_SIZE = 24
MARK_CLEARANCE = 10
_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")


class GlowLogo(QLabel):
    """Menu-bar brand mark with a rotating aurora ring and pulsing halo."""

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
        if pixmap is not None and not pixmap.isNull():
            self.setPixmap(pixmap)
        self._tokens = dict(tokens or {})
        self._animated = True
        self._hover = 0.0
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

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover = 1.0
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover = 0.0
        self.update()
        super().leaveEvent(event)

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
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
        side = min(w, h)
        cx, cy = side / 2.0, h / 2.0
        aurora = self._aurora()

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

        prism = art_pixmap(CRYSTAL_PRISM)
        if self._size >= 48 and not prism.isNull():
            sway = math.sin(phase * 0.55) * 6.0
            paint_centered_pixmap(painter, cx, cy + w * 0.03, w * 1.02, prism, rotation=sway, opacity=0.44)

        side = w * 0.55
        depth = w * 0.072
        radius = w * 0.17
        body = QRectF(cx - side / 2.0, cy - side / 2.0 - depth * 0.35, side, side)

        # Orbit ring lives behind the cube and drifts with a slow tilt.
        painter.save()
        painter.translate(cx, cy + depth * 0.15)
        painter.rotate(-16.0 + 5.0 * math.sin(phase * 0.45))
        orbit = QRectF(-side * 1.28, -side * 0.40, side * 2.56, side * 0.80)
        ring = QColor(aurora[2])
        ring.setAlphaF(0.46)
        painter.setPen(QPen(ring, 1.1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(orbit)
        moon_angle = phase * 0.75
        moon = QColor("#ffffff")
        moon.setAlphaF(0.9)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(moon)
        painter.drawEllipse(
            QPointF(math.cos(moon_angle) * side * 1.28, math.sin(moon_angle) * side * 0.40),
            2.0,
            2.0,
        )
        painter.restore()

        # Ground shadow anchors the badge as a physical object.
        shadow = QRadialGradient(QPointF(cx, body.bottom() + depth * 0.95), side * 0.62)
        shadow.setColorAt(0.0, QColor(0, 0, 0, 96))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow)
        painter.drawEllipse(QPointF(cx, body.bottom() + depth * 0.95), side * 0.62, depth * 1.55)

        # Extruded side and bottom faces.
        side_color = QColor(aurora[1]).darker(175)
        side_grad = QLinearGradient(body.topLeft(), body.bottomRight())
        side_grad.setColorAt(0.0, QColor(aurora[0]).darker(155))
        side_grad.setColorAt(0.55, side_color)
        side_grad.setColorAt(1.0, QColor(aurora[2]).darker(190))
        extrude = QPainterPath()
        extrude.addRoundedRect(body.translated(depth, depth), radius, radius)
        painter.setBrush(QBrush(side_grad))
        painter.setPen(QPen(QColor(0, 0, 0, 36), 0.8))
        painter.drawPath(extrude)

        joints = QPainterPath()
        joints.moveTo(body.topRight())
        joints.lineTo(body.topRight() + QPointF(depth, depth))
        joints.lineTo(body.bottomRight() + QPointF(depth, depth))
        joints.lineTo(body.bottomRight())
        joints.closeSubpath()
        painter.setBrush(QColor(255, 255, 255, 16))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(joints)

        front = QPainterPath()
        front.addRoundedRect(body, radius, radius)
        face = QLinearGradient(body.topLeft(), body.bottomRight())
        face.setColorAt(0.0, QColor(aurora[0]).lighter(160))
        face.setColorAt(0.44, QColor(aurora[0]))
        face.setColorAt(0.76, QColor(aurora[1]))
        face.setColorAt(1.0, QColor(aurora[2]).darker(112))
        painter.setBrush(QBrush(face))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(front)

        # Specular crown, moving glint and rim, all clipped to the glass face.
        painter.save()
        painter.setClipPath(front)
        crown = QLinearGradient(body.topLeft(), QPointF(body.left(), body.center().y()))
        crown.setColorAt(0.0, QColor(255, 255, 255, 96))
        crown.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(body, crown)

        sweep = (phase * 0.30) % 1.0
        x = body.left() - body.width() * 0.45 + sweep * body.width() * 1.9
        band = QPolygonF(
            [
                QPointF(x, body.top()),
                QPointF(x + body.width() * 0.26, body.top()),
                QPointF(x + body.width() * 0.06, body.bottom()),
                QPointF(x - body.width() * 0.20, body.bottom()),
            ]
        )
        glint = QColor(255, 255, 255, 60)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glint)
        painter.drawPolygon(band)
        painter.restore()

        spec = QPen(QColor(255, 255, 255, 96), 1.0)
        painter.setPen(spec)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(front)

        font = QFont(self.font())
        font.setWeight(QFont.Weight.ExtraBold)
        font.setPixelSize(max(12, int(side * 0.50)))
        painter.setFont(font)
        glyph = Qt.AlignmentFlag.AlignCenter
        text_rect = body.translated(0.0, -1.0)
        painter.setPen(QColor(4, 8, 22, 96))
        painter.drawText(text_rect.translated(0.0, 1.6), glyph, "K")
        painter.setPen(QColor("#ffffff"))
        painter.drawText(text_rect, glyph, "K")
        painter.end()


class CrystalMark(QWidget):
    """Faceted crystal emblem painted from the generated prism artwork.

    Wraps the crystal in a breathing aurora halo, a tilted orbit ring and a
    slow 3D sway so the splash reads as a lit product gem instead of a flat
    glyph. Honours reduced motion by holding the rest pose.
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

        prism = art_pixmap(CRYSTAL_PRISM)
        if not prism.isNull():
            sway = math.sin(phase * 0.6) * 7.0
            bob = math.sin(phase * 0.9) * side * 0.025
            paint_centered_pixmap(painter, cx, cy + bob, side * 0.86, prism, rotation=sway, opacity=1.0)
        painter.end()
