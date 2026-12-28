"""3D glass welcome hero for an empty editor group.

Replaces the flat start pane with an animated layer: a faceted glass orb with
rotating orbit rings, a gradient title, and a grid of glass action cards that
lift and catch a cursor-following specular glare on hover. Everything is painted
with QPainter over the live aurora canvas, so no extra textures ship with the app.
"""
from __future__ import annotations

import math
from pathlib import Path

from aura.branding import APP_DISPLAY_NAME
from aura.ui.qt import (
    QBrush,
    QColor,
    QEasingCurve,
    QElapsedTimer,
    QFont,
    QFontMetrics,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QPolygonF,
    QRadialGradient,
    QRectF,
    QSizePolicy,
    Qt,
    QTimer,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.ambient_backdrop import paint_ambient
from aura.ui.widgets.art_assets import CRYSTAL_ORB, CRYSTAL_PRISM, art_pixmap, paint_centered_pixmap
from aura.ui.widgets.file_icons import file_icon, ui_icon

_TITLE_METRICS_CACHE: dict[str, tuple[int, int]] = {}
_ORBIT_PERIOD_MS = 33

# Floating glass shards: fx, fy, size, base angle, phase offset, aurora index.
_SHARDS: tuple[tuple[float, float, float, float, float, int], ...] = (
    (0.09, 0.20, 30.0, -18.0, 0.0, 0),
    (0.91, 0.16, 22.0, 24.0, 1.3, 1),
    (0.12, 0.82, 18.0, 38.0, 2.4, 2),
    (0.88, 0.78, 34.0, -30.0, 3.1, 1),
    (0.78, 0.08, 14.0, 12.0, 4.2, 2),
    (0.22, 0.06, 12.0, -20.0, 5.0, 0),
)


def _is_light(tokens: dict) -> bool:
    return QColor(str(tokens.get("bg") or "#121316")).lightness() > 128


def _aurora(tokens: dict) -> tuple[str, str, str]:
    colors = tokens.get("aurora")
    if isinstance(colors, (list, tuple)) and len(colors) >= 3:
        return (str(colors[0]), str(colors[1]), str(colors[2]))
    return ("#4d6bff", "#8b5cf6", "#22d3ee")


def _specular_scale(tokens: dict | None) -> float:
    """Theme specular weight relative to the default pack."""
    return max(0.45, float((tokens or {}).get("specular_weight") or 0.88) / 0.88)


def _shadow_scale(tokens: dict | None) -> float:
    """Theme shadow weight relative to the default pack."""
    return max(0.55, float((tokens or {}).get("shadow_weight") or 0.40) / 0.40)


class AuroraOrb(QWidget):
    """Animated 3D glass sphere with rotating orbit rings and a specular rim."""

    def __init__(self, tokens: dict | None = None, diameter: int = 132, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self._diameter = diameter
        self._phase = 0.0
        self._animated = True
        self._parallax = (0.0, 0.0)
        self.setFixedSize(diameter, diameter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(_ORBIT_PERIOD_MS)
        self._timer.timeout.connect(self._tick)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self.update()

    def set_parallax(self, x: float, y: float) -> None:
        """Shift the light source and rings with the pointer for a pseudo-3D feel."""
        x = max(-1.0, min(1.0, float(x)))
        y = max(-1.0, min(1.0, float(y)))
        if abs(x - self._parallax[0]) < 0.01 and abs(y - self._parallax[1]) < 0.01:
            return
        self._parallax = (x, y)
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if not self._animated:
            self._parallax = (0.0, 0.0)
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

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) * 0.335
        aurora = _aurora(self._tokens)
        phase = self._phase
        px, py = self._parallax
        spec_scale = _specular_scale(self._tokens)

        halo = QRadialGradient(
            QPointF(cx + px * radius * 0.28, cy + py * radius * 0.28), min(w, h) * 0.52
        )
        hc = QColor(aurora[1])
        hc.setAlphaF(0.30)
        hm = QColor(aurora[0])
        hm.setAlphaF(0.14)
        he = QColor(aurora[2])
        he.setAlphaF(0.0)
        halo.setColorAt(0.0, hc)
        halo.setColorAt(0.5, hm)
        halo.setColorAt(1.0, he)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(QPointF(cx, cy), min(w, h) * 0.52, min(w, h) * 0.52)

        for index in range(2):
            painter.save()
            painter.translate(cx, cy)
            tilt = -24.0 + index * 48.0 + 9.0 * math.sin(0.55 * phase + index * 1.3) + px * 9.0
            painter.rotate(tilt)
            ring = QColor(aurora[2] if index == 0 else aurora[1])
            ring.setAlphaF(0.55)
            painter.setPen(QPen(ring, 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(-radius * 1.44, -radius * 0.40, radius * 2.88, radius * 0.80))
            orbit = phase * 0.95 + index * 2.1
            moon = QColor("#ffffff")
            moon.setAlphaF(0.92)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(moon))
            mx = math.cos(orbit) * radius * 1.44
            my = math.sin(orbit) * radius * 0.40
            painter.drawEllipse(QPointF(mx, my), 2.6, 2.6)
            painter.restore()

        light_x = cx - radius * 0.34 + px * radius * 0.20
        light_y = cy - radius * 0.40 + py * radius * 0.20
        body = QRadialGradient(QPointF(light_x, light_y), radius * 1.75)
        top = QColor(aurora[0]).lighter(150)
        mid = QColor(aurora[0])
        deep = QColor(aurora[1]).darker(150)
        body.setColorAt(0.0, top)
        body.setColorAt(0.48, mid)
        body.setColorAt(1.0, deep)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(body))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        sphere = QPainterPath()
        sphere.addEllipse(QPointF(cx, cy), radius, radius)
        orb_art = art_pixmap(CRYSTAL_ORB)
        if not orb_art.isNull():
            painter.save()
            painter.setClipPath(sphere)
            sway = math.sin(phase * 0.55) * 8.0
            paint_centered_pixmap(painter, cx, cy, radius * 2.04, orb_art, rotation=sway, opacity=0.95)
            wash = QLinearGradient(QPointF(cx - radius, cy - radius), QPointF(cx + radius, cy + radius))
            wash.setColorAt(0.0, QColor(aurora[0]))
            wash.setColorAt(0.5, QColor(aurora[1]))
            wash.setColorAt(1.0, QColor(aurora[2]))
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
            painter.setOpacity(0.34)
            painter.fillRect(QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0), wash)
            painter.restore()
        painter.save()
        painter.setClipPath(sphere)
        for index in range(2):
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(math.degrees(phase * 0.35 + index * 1.7))
            ribbon = QColor(
                255, 255, 255, min(255, int((36 if index == 0 else 22) * spec_scale))
            )
            painter.setPen(QPen(ribbon, radius * 0.18, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(-radius * 0.95, -radius * 0.52, radius * 1.90, radius * 1.04))
            painter.restore()
        painter.restore()

        gloss_center = QPointF(light_x - radius * 0.02, light_y + radius * 0.02)
        gloss = QRadialGradient(gloss_center, radius * 0.62)
        gl0 = QColor(255, 255, 255, min(255, int(175 * spec_scale)))
        gl1 = QColor(255, 255, 255, 0)
        gloss.setColorAt(0.0, gl0)
        gloss.setColorAt(1.0, gl1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gloss))
        painter.drawEllipse(gloss_center, radius * 0.36, radius * 0.24)

        rim = QColor(aurora[2])
        rim.setAlphaF(min(1.0, 0.75 * spec_scale))
        arc = QPainterPath()
        arc.arcMoveTo(QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0), -38.0)
        arc.arcTo(QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0), -38.0, 86.0)
        painter.setPen(QPen(rim, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(arc)
        painter.end()


class GradientTitle(QWidget):
    """Display title painted with the palette's aurora gradient."""

    def __init__(self, text: str, tokens: dict | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = text
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._font = QFont("Plus Jakarta Sans")
        self._font.setPixelSize(34)
        self._font.setWeight(QFont.Weight.DemiBold)
        self._font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.4)
        # Font lookup on Windows is expensive; five editor groups build a hero
        # at startup, so cache the measured height/width per title text.
        cached = _TITLE_METRICS_CACHE.get(text)
        if cached is None:
            metrics = QFontMetrics(self._font)
            cached = (metrics.height() + 8, metrics.horizontalAdvance(text) + 32)
            _TITLE_METRICS_CACHE[text] = cached
        self.setFixedHeight(cached[0])
        self.setMinimumWidth(cached[1])
        self._px = 0.0
        self._py = 0.0
        self._animated = True
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._title_timer = QTimer(self)
        self._title_timer.setInterval(_ORBIT_PERIOD_MS)
        self._title_timer.timeout.connect(self._tick_title)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if self._animated and self.isVisible():
            self._clock.restart()
            self._title_timer.start()
        else:
            self._title_timer.stop()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._clock.restart()
            self._title_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._title_timer.stop()

    def _tick_title(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        self.update()

    def set_parallax(self, x: float, y: float) -> None:
        """Nudge the title with the pointer for depth (a few logical pixels)."""
        x = max(-1.0, min(1.0, float(x)))
        y = max(-1.0, min(1.0, float(y)))
        if abs(x - self._px) < 0.01 and abs(y - self._py) < 0.01:
            return
        self._px, self._py = x, y
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(self._font)
        metrics = QFontMetrics(self._font)
        text_width = float(metrics.horizontalAdvance(self._text))
        rect = QRectF((self.width() - text_width) / 2.0, 0.0, text_width, float(self.height()))
        rect = rect.translated(self._px * 9.0, self._py * 3.0)
        aurora = _aurora(self._tokens)
        soft = str(self._tokens.get("accent_soft") or aurora[0])
        grad = QLinearGradient(0.0, 0.0, float(self.width()), 0.0)
        grad.setColorAt(0.0, QColor(soft))
        # Slow breathing shift keeps the display title alive without noise.
        mid = 0.52 + (0.10 * math.sin(0.8 * self._phase) if self._animated else 0.0)
        grad.setColorAt(mid, QColor(aurora[1]))
        grad.setColorAt(1.0, QColor(aurora[2]))
        painter.setPen(QPen(QBrush(grad), 1.0))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self._text)
        painter.end()


class GlassCard(QWidget):
    """Interactive glass tile: lifts, glows and catches a glare under the cursor."""

    clicked = Signal()

    def __init__(
        self,
        icon_name: str,
        title: str,
        description: str,
        shortcut: str,
        tokens: dict | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("heroCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self.setAccessibleName(f"{title} ({shortcut})")
        self.setAccessibleDescription(description)
        self.setMinimumSize(150, 58)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self._icon_name = icon_name
        self._hover = 0.0
        self._press = 0.0
        self._glare = QPointF(-1.0, -1.0)
        self._tilt = (0.0, 0.0)
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen = -1.0
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(480)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._armed = False
        self._press_anim = QVariantAnimation(self)
        self._press_anim.setDuration(150)
        self._press_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._press_anim.valueChanged.connect(self._on_press_value)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 14, 10)
        lay.setSpacing(12)
        self._icon = QLabel(self)
        self._icon.setObjectName("heroCardIcon")
        self._icon.setFixedSize(34, 34)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._icon)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        self._title = QLabel(title, self)
        self._title.setObjectName("heroCardTitle")
        text_col.addWidget(self._title)
        self._desc = QLabel(description, self)
        self._desc.setObjectName("heroCardDesc")
        text_col.addWidget(self._desc)
        lay.addLayout(text_col, 1)

        self._shortcut = QLabel(shortcut, self)
        self._shortcut.setObjectName("heroShortcut")
        self._shortcut.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._shortcut, 0, Qt.AlignmentFlag.AlignVCenter)

        for child in (self._icon, self._title, self._desc, self._shortcut):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._refresh_icon()

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self._refresh_icon()
        self.update()

    def _refresh_icon(self) -> None:
        color = str(self._tokens.get("accent_soft") or "#8aabf9")
        icon = ui_icon(self._icon_name, color, size=18)
        if icon.isNull():
            self._icon.setText("\u25c6")
        else:
            self._icon.setPixmap(icon.pixmap(18, 18))

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def _on_press_value(self, value) -> None:
        self._press = float(value)
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def _animate_press(self, target: float) -> None:
        self._press_anim.stop()
        self._press_anim.setStartValue(self._press)
        self._press_anim.setEndValue(target)
        self._press_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().enterEvent(event)
        self._animate_hover(1.0)
        try:
            from aura.ui.motion import motion_allowed

            if motion_allowed():
                self._sheen_anim.stop()
                self._sheen_anim.setStartValue(0.0)
                self._sheen_anim.setEndValue(1.0)
                self._sheen_anim.start()
        except Exception:
            pass

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().leaveEvent(event)
        self._glare = QPointF(-1.0, -1.0)
        self._sheen_anim.stop()
        self._sheen = -1.0
        self._tilt = (0.0, 0.0)
        self._animate_hover(0.0)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._glare = QPointF(event.position())
        width = max(1.0, float(self.width()))
        height = max(1.0, float(self.height()))
        self._tilt = (
            max(-1.0, min(1.0, (self._glare.x() / width) * 2.0 - 1.0)),
            max(-1.0, min(1.0, (self._glare.y() / height) * 2.0 - 1.0)),
        )
        self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._armed = True
            self._animate_press(1.0)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and (self._armed or self._press > 0.0):
            self._armed = False
            self._animate_press(0.0)
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = 14.0
        hover = max(0.0, min(1.0, self._hover))
        lift = max(0.0, 0.35 + 0.65 * hover - 0.30 * self._press)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        light = _is_light(self._tokens)
        accent = QColor(str(self._tokens.get("accent") or "#6c94f5"))

        tilt_x, tilt_y = self._tilt
        shadow_scale = _shadow_scale(self._tokens)
        painter.setPen(Qt.PenStyle.NoPen)
        for step, alpha in enumerate((0.05, 0.08, 0.12)):
            offset = (2.0 + step * 3.0) * lift + tilt_y * 3.0 * hover
            shift = tilt_x * 2.4 * hover
            painter.setBrush(QColor(0, 0, 0, int(255 * alpha * lift * shadow_scale)))
            painter.drawRoundedRect(
                rect.adjusted(-step * 0.5 + shift, offset, step * 0.5 + shift, offset),
                radius + step,
                radius + step,
            )

        if light:
            top = QColor(255, 255, 255, int(224 + 26 * hover))
            bottom = QColor(242, 245, 252, int(150 + 40 * hover))
        else:
            top = QColor(255, 255, 255, int(22 + 22 * hover))
            bottom = QColor(255, 255, 255, int(7 + 10 * hover))
        fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        fill.setColorAt(0.0, top)
        fill.setColorAt(1.0, bottom)
        painter.setBrush(QBrush(fill))
        painter.drawRoundedRect(rect, radius, radius)

        if 0.0 <= self._sheen <= 1.0:
            clip = QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            painter.save()
            painter.setClipPath(clip)
            band = max(36.0, self.width() * 0.22)
            travel = self.width() + band * 2.0
            x = rect.left() - band + travel * self._sheen
            slant = 26.0
            path = QPainterPath()
            path.moveTo(x, rect.top())
            path.lineTo(x + band, rect.top())
            path.lineTo(x + band - slant, rect.bottom())
            path.lineTo(x - slant, rect.bottom())
            path.closeSubpath()
            sheen = QLinearGradient(QPointF(x, rect.top()), QPointF(x + band, rect.top()))
            edge = QColor(255, 255, 255, 0)
            core = QColor(255, 255, 255, 26 if light else 34)
            sheen.setColorAt(0.0, edge)
            sheen.setColorAt(0.5, core)
            sheen.setColorAt(1.0, edge)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.fillPath(path, QBrush(sheen))
            painter.restore()

        if hover > 0.01 and self._glare.x() >= 0.0:
            clip = QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            painter.save()
            painter.setClipPath(clip)
            reach = max(self.width(), self.height()) * 0.9
            glare = QRadialGradient(self._glare, reach)
            hot = QColor(accent)
            hot.setAlphaF(0.24 * hover)
            warm = QColor(accent)
            warm.setAlphaF(0.09 * hover)
            cool = QColor(accent)
            cool.setAlphaF(0.0)
            glare.setColorAt(0.0, hot)
            glare.setColorAt(0.45, warm)
            glare.setColorAt(1.0, cool)
            painter.fillRect(rect, QBrush(glare))
            painter.restore()

        border = QColor(accent)
        border.setAlphaF((0.20 if light else 0.15) + 0.55 * hover)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(border, 1.0 + 0.6 * hover))
        painter.drawRoundedRect(rect, radius, radius)

        specular = QColor(
            255,
            255,
            255,
            min(
                255,
                int(
                    ((70 + 110 * hover) if not light else (210 + 45 * hover))
                    * _specular_scale(self._tokens)
                ),
            ),
        )
        painter.setPen(QPen(specular, 1.0))
        inset = radius * 0.9
        painter.drawLine(
            QPointF(rect.left() + inset, rect.top() + 1.0),
            QPointF(rect.right() - inset, rect.top() + 1.0),
        )

        if self.hasFocus():
            focus = QColor(accent)
            focus.setAlphaF(0.9)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(focus, 1.6))
            painter.drawRoundedRect(rect.adjusted(-0.5, -0.5, 0.5, 0.5), radius + 1.0, radius + 1.0)
            halo = QColor(accent)
            halo.setAlphaF(0.30)
            painter.setPen(QPen(halo, 1.0))
            painter.drawRoundedRect(rect.adjusted(-2.5, -2.5, 2.5, 2.5), radius + 3.0, radius + 3.0)
        painter.end()


class RecentChip(QWidget):
    """Compact glass chip for a recent file on the hero's recent strip."""

    clicked = Signal(str)

    def __init__(
        self,
        path: str,
        tokens: dict | None = None,
        parent: QWidget | None = None,
        *,
        icon_name: str = "",
        label: str = "",
        payload: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self._payload = payload if payload is not None else path
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self._hover = 0.0
        self._sheen = -1.0
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(420)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self.setObjectName("heroRecentChip")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(30)
        self.setMinimumWidth(120)
        self.setMaximumWidth(244 if icon_name else 210)
        self.setToolTip(path)
        self.setAccessibleName(f"Open recent file {Path(path).name}")
        self._icon = QLabel(self)
        self._icon.setFixedSize(16, 16)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon_name:
            tint = str(self._tokens.get("text_muted") or "#8b8e96")
            icon = ui_icon(icon_name, tint, 14)
        else:
            icon = file_icon(path, 14)
        if not icon.isNull():
            self._icon.setPixmap(icon.pixmap(14, 14))
        metrics = QFontMetrics(self.font())
        caption = label or f"{Path(path).name}  ·  {Path(path).parent.name}"
        self._text = metrics.elidedText(caption, Qt.TextElideMode.ElideMiddle, 164)
        self._icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self.update()

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        try:
            from aura.ui.motion import motion_allowed

            if motion_allowed():
                self._sheen_anim.stop()
                self._sheen_anim.setStartValue(0.0)
                self._sheen_anim.setEndValue(1.0)
                self._sheen_anim.start()
        except Exception:
            pass
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        self._sheen_anim.stop()
        self._sheen = -1.0
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self._payload)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self._payload)
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = 9.0
        light = _is_light(self._tokens)
        accent = QColor(str(self._tokens.get("accent") or "#6c94f5"))
        hover = max(0.0, min(1.0, self._hover))
        if light:
            fill = QColor(255, 255, 255, int(190 + 45 * hover))
        else:
            fill = QColor(255, 255, 255, int(20 + 16 * hover))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, radius, radius)
        if 0.0 <= self._sheen <= 1.0:
            clip = QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            painter.save()
            painter.setClipPath(clip)
            band = max(20.0, self.width() * 0.28)
            x = rect.left() - band + (self.width() + band * 2.0) * self._sheen
            path = QPainterPath()
            path.moveTo(x, rect.top())
            path.lineTo(x + band, rect.top())
            path.lineTo(x + band - 14.0, rect.bottom())
            path.lineTo(x - 14.0, rect.bottom())
            path.closeSubpath()
            sheen = QLinearGradient(QPointF(x, rect.top()), QPointF(x + band, rect.top()))
            edge = QColor(255, 255, 255, 0)
            core = QColor(255, 255, 255, 26 if light else 34)
            sheen.setColorAt(0.0, edge)
            sheen.setColorAt(0.5, core)
            sheen.setColorAt(1.0, edge)
            painter.fillPath(path, QBrush(sheen))
            painter.restore()
        border = QColor(accent)
        border.setAlphaF((0.22 if light else 0.16) + (0.43 if light else 0.49) * hover)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, radius, radius)
        if self.hasFocus():
            focus = QColor(accent)
            focus.setAlphaF(0.9)
            painter.setPen(QPen(focus, 1.4))
            painter.drawRoundedRect(rect.adjusted(-1.0, -1.0, 1.0, 1.0), radius + 1.0, radius + 1.0)
        painter.end()

        self._icon.move(8, (self.height() - 16) // 2)
        self._icon.show()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        color = QColor(str(self._tokens.get("text") or "#e8e9ee"))
        color.setAlphaF(0.72 + 0.2 * max(0.0, min(1.0, self._hover)))
        painter.setPen(color)
        painter.drawText(
            QRectF(28.0, 0.0, float(self.width() - 36), float(self.height())),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self._text,
        )
        painter.end()


class WelcomeHero(QWidget):
    """Empty-state hero: orb, gradient title and a 2x3 grid of glass actions."""

    new_file_requested = Signal()
    open_file_requested = Signal()
    open_folder_requested = Signal()
    command_palette_requested = Signal()
    terminal_requested = Signal()
    agent_requested = Signal()
    file_requested = Signal(str)
    session_requested = Signal(str)

    def __init__(self, tokens: dict | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("welcomeOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        self._theme_name = "dark"
        self._animated = True
        self._ambient_enabled = True
        self._depth_scale = 1.0
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._wash_timer = QTimer(self)
        self._wash_timer.setInterval(50)
        self._wash_timer.timeout.connect(self._tick_wash)
        self._parallax = (0.0, 0.0)
        self._parallax_target = (0.0, 0.0)
        self.setMouseTracking(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(0)
        lay.addStretch(1)

        self.orb = AuroraOrb(self._tokens, 120, self)
        orb_row = QHBoxLayout()
        orb_row.setContentsMargins(0, 0, 0, 0)
        orb_row.addStretch(1)
        orb_row.addWidget(self.orb)
        orb_row.addStretch(1)
        lay.addLayout(orb_row)
        lay.addSpacing(2)

        self.title = GradientTitle(APP_DISPLAY_NAME, self._tokens, self)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.addStretch(1)
        title_row.addWidget(self.title)
        title_row.addStretch(1)
        lay.addLayout(title_row)
        lay.addSpacing(2)

        subtitle = QLabel("Local-first AI coding environment \u2014 start a file or open a folder", self)
        subtitle.setObjectName("welcomeSubtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setWordWrap(True)
        lay.addWidget(subtitle)
        lay.addSpacing(18)

        self._grid_wrap = QWidget(self)
        self._grid_wrap.setObjectName("heroGridWrap")
        self._grid_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._grid_wrap.setMinimumWidth(0)
        self._grid_wrap.setMaximumWidth(640)
        self._grid = QGridLayout(self._grid_wrap)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(12)
        self._grid.setVerticalSpacing(12)
        self._columns = 0
        self.cards: list[GlassCard] = []
        specs = (
            ("new_file", "New File", "Start a blank buffer", "Ctrl+N", self.new_file_requested),
            ("file", "Open File", "Browse files on disk", "Ctrl+O", self.open_file_requested),
            ("open_folder", "Open Folder", "Choose a folder", "Ctrl+Shift+O", self.open_folder_requested),
            ("search", "Command Palette", "Run any editor command", "Ctrl+K", self.command_palette_requested),
            ("terminal", "Terminal", "Open the integrated shell", "Ctrl+`", self.terminal_requested),
            ("agent", "AI Agent", "Build or fix with AI", "Ctrl+Alt+B", self.agent_requested),
        )
        for icon_name, title, description, shortcut, signal in specs:
            card = GlassCard(icon_name, title, description, shortcut, self._tokens, self._grid_wrap)
            card.clicked.connect(signal.emit)
            self.cards.append(card)
        self._relayout_cards(2)
        grid_row = QHBoxLayout()
        grid_row.setContentsMargins(0, 0, 0, 0)
        grid_row.addStretch(1)
        grid_row.addWidget(self._grid_wrap)
        grid_row.addStretch(1)
        lay.addLayout(grid_row)

        self._recent_wrap = QWidget(self)
        self._recent_wrap.setObjectName("heroRecent")
        self._recent_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        recent_lay = QVBoxLayout(self._recent_wrap)
        recent_lay.setContentsMargins(0, 0, 0, 0)
        recent_lay.setSpacing(6)
        self._recent_caption = QLabel("RECENT", self._recent_wrap)
        self._recent_caption.setObjectName("heroRecentCaption")
        self._recent_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        recent_lay.addWidget(self._recent_caption)
        self._recent_row = QHBoxLayout()
        self._recent_row.setContentsMargins(0, 0, 0, 0)
        self._recent_row.setSpacing(8)
        recent_lay.addLayout(self._recent_row)
        recent_row_wrap = QHBoxLayout()
        recent_row_wrap.setContentsMargins(0, 0, 0, 0)
        recent_row_wrap.addStretch(1)
        recent_row_wrap.addWidget(self._recent_wrap)
        recent_row_wrap.addStretch(1)
        lay.addSpacing(14)
        lay.addLayout(recent_row_wrap)
        self._recent_chips: list[RecentChip] = []
        self._recent_wrap.hide()

        self._sessions_wrap = QWidget(self)
        self._sessions_wrap.setObjectName("heroRecent")
        self._sessions_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        sessions_lay = QVBoxLayout(self._sessions_wrap)
        sessions_lay.setContentsMargins(0, 0, 0, 0)
        sessions_lay.setSpacing(6)
        self._sessions_caption = QLabel("RECENT SESSIONS", self._sessions_wrap)
        self._sessions_caption.setObjectName("heroRecentCaption")
        self._sessions_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sessions_lay.addWidget(self._sessions_caption)
        self._sessions_row = QHBoxLayout()
        self._sessions_row.setContentsMargins(0, 0, 0, 0)
        self._sessions_row.setSpacing(8)
        sessions_lay.addLayout(self._sessions_row)
        sessions_row_wrap = QHBoxLayout()
        sessions_row_wrap.setContentsMargins(0, 0, 0, 0)
        sessions_row_wrap.addStretch(1)
        sessions_row_wrap.addWidget(self._sessions_wrap)
        sessions_row_wrap.addStretch(1)
        lay.addSpacing(10)
        lay.addLayout(sessions_row_wrap)
        self._session_chips: list[RecentChip] = []
        self._sessions_wrap.hide()

        lay.addSpacing(14)
        hints = QWidget(self)
        hints.setObjectName("heroHints")
        hints.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        hints_row = QHBoxLayout(hints)
        hints_row.setContentsMargins(0, 0, 0, 0)
        hints_row.setSpacing(6)
        hints_row.addStretch(1)
        for key, label in (
            ("Ctrl+K", "Commands"),
            ("Ctrl+P", "Files"),
            ("Ctrl+`", "Terminal"),
        ):
            cap = QLabel(key, hints)
            cap.setObjectName("heroKeycap")
            desc = QLabel(label, hints)
            desc.setObjectName("heroHintLabel")
            hints_row.addWidget(cap)
            hints_row.addWidget(desc)
            hints_row.addSpacing(10)
        hints_row.addStretch(1)
        lay.addWidget(hints)
        lay.addStretch(2)

    def _relayout_cards(self, columns: int) -> None:
        """Rearrange the action grid so it always fits the editor column."""
        if columns == self._columns:
            return
        self._columns = columns
        for index, card in enumerate(self.cards):
            self._grid.addWidget(card, index // columns, index % columns)
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 1 if columns > 1 else 0)
        self._grid_wrap.setMaximumWidth(640 if columns > 1 else 340)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._relayout_cards(2 if self.width() >= 620 else 1)
        compact = self.width() < 620 and self.height() < 720
        self.orb.setVisible(not compact)

    def apply_theme(self, tokens: dict, theme_name: str = "") -> None:
        self._tokens = dict(tokens or DEFAULT_TOKENS)
        if theme_name:
            self._theme_name = theme_name
        self.orb.set_tokens(self._tokens)
        self.title.set_tokens(self._tokens)
        for card in self.cards:
            card.set_tokens(self._tokens)
        for chip in getattr(self, "_recent_chips", []):
            chip.set_tokens(self._tokens)
        for chip in getattr(self, "_session_chips", []):
            chip.set_tokens(self._tokens)
        self.update()

    def set_recents(self, paths: list[str]) -> None:
        """Show up to four recently opened files as glass chips (hidden when empty)."""
        for chip in getattr(self, "_recent_chips", []):
            chip.setParent(None)
            chip.deleteLater()
        self._recent_chips = []
        shown = 0
        for raw in paths or []:
            path = str(raw or "")
            if not path or not Path(path).is_file():
                continue
            chip = RecentChip(path, self._tokens, self._recent_wrap)
            chip.clicked.connect(self.file_requested.emit)
            self._recent_row.addWidget(chip)
            self._recent_chips.append(chip)
            shown += 1
            if shown >= 4:
                break
        self._recent_wrap.setVisible(shown > 0)

    def set_recent_sessions(self, sessions: list[tuple[str, str]]) -> None:
        """Show up to four recent chats as glass chips (hidden when empty)."""
        for chip in getattr(self, "_session_chips", []):
            chip.setParent(None)
            chip.deleteLater()
        self._session_chips = []
        shown = 0
        for entry in sessions or []:
            if isinstance(entry, (tuple, list)) and len(entry) >= 2:
                session_id, title = str(entry[0] or ""), str(entry[1] or "Untitled session")
            else:
                session_id, title = str(entry or ""), "Untitled session"
            if not session_id:
                continue
            chip = RecentChip(
                session_id,
                self._tokens,
                self._sessions_wrap,
                icon_name="history",
                label=title,
                payload=session_id,
            )
            chip.setAccessibleName(f"Resume session {title}")
            chip.clicked.connect(self.session_requested.emit)
            self._sessions_row.addWidget(chip)
            self._session_chips.append(chip)
            shown += 1
            if shown >= 4:
                break
        self._sessions_wrap.setVisible(shown > 0)

    def set_depth_scale(self, scale: float) -> None:
        """Follow the user's Depth Level for the hero's ambient stage."""
        scale = max(0.4, min(1.6, float(scale)))
        if abs(scale - self._depth_scale) < 0.001:
            return
        self._depth_scale = scale
        self.update()

    def set_ambient_enabled(self, enabled: bool) -> None:
        """Follow the ambient-background setting: flat editor fill when off."""
        enabled = bool(enabled)
        if enabled == self._ambient_enabled:
            return
        self._ambient_enabled = enabled
        if not enabled:
            self._wash_timer.stop()
        elif self._animated and self.isVisible():
            self._clock.restart()
            self._wash_timer.start()
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        self.orb.set_animated(self._animated)
        self.title.set_animated(self._animated)
        if not self._animated:
            self._parallax = (0.0, 0.0)
            self._parallax_target = (0.0, 0.0)
            self.orb.set_parallax(0.0, 0.0)
            self.title.set_parallax(0.0, 0.0)
        if self._animated and self.isVisible() and self._ambient_enabled:
            self._clock.restart()
            self._wash_timer.start()
        else:
            self._wash_timer.stop()
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._animated and self.width() > 0 and self.height() > 0:
            pos = event.position()
            nx = max(-1.0, min(1.0, (pos.x() / self.width() - 0.5) * 2.0))
            ny = max(-1.0, min(1.0, (pos.y() / self.height() - 0.5) * 2.0))
            self._parallax_target = (nx, ny)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._parallax_target = (0.0, 0.0)
        super().leaveEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._clock.restart()
            if self._ambient_enabled:
                self._wash_timer.start()
            if not getattr(self, "_cards_entered", False):
                self._cards_entered = True
                try:
                    from aura.ui.motion import stagger_fade

                    stagger_fade(self.cards, step=55, duration=240)
                except Exception:
                    pass

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._wash_timer.stop()

    def _tick_wash(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        px, py = self._parallax
        tx, ty = self._parallax_target
        px += (tx - px) * 0.14
        py += (ty - py) * 0.14
        self._parallax = (px, py)
        self.orb.set_parallax(px, py)
        self.title.set_parallax(px, py)
        self.update()

    def _paint_shards(self, painter: QPainter, phase: float) -> None:
        """Floating 3D glass shards around the hero (skipped on narrow editors)."""
        if self.width() < 560 or self.height() < 420:
            return
        aurora = _aurora(self._tokens)
        spec_scale = _specular_scale(self._tokens)
        shadow_scale = _shadow_scale(self._tokens)
        w, h = float(self.width()), float(self.height())
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        px, py = self._parallax
        for fx, fy, size, angle, offset, color_index in _SHARDS:
            depth = size * 0.30
            cx = fx * w + px * depth
            cy = fy * h + math.sin(phase * 0.6 + offset) * 7.0 + py * depth * 0.6
            spin = angle + math.sin(phase * 0.4 + offset) * 14.0
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(spin)
            rect = QRectF(-size / 2.0, -size / 2.0, size, size)
            radius = size * 0.20
            color = QColor(aurora[color_index])

            # Soft ground glow beneath the floating prism.
            halo = QRadialGradient(QPointF(0.0, size * 0.32), size * 0.9)
            halo.setColorAt(
                0.0,
                QColor(color.red(), color.green(), color.blue(), min(255, int(58 * shadow_scale))),
            )
            halo.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(QPointF(0.0, size * 0.32), size * 0.9, size * 0.48)

            # Thin extruded slab: the visible side face shifts as it turns.
            turn = phase * 0.72 + offset
            extruded = size * (0.16 + 0.11 * (0.5 + 0.5 * math.cos(turn)))
            ox = extruded * math.cos(turn * 0.7)
            oy = extruded * math.sin(turn * 0.7) + size * 0.08
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color.red(), color.green(), color.blue(), 38))
            painter.drawRoundedRect(rect.translated(ox, oy), radius, radius)

            side = QPolygonF(
                [
                    rect.topRight(),
                    rect.topRight() + QPointF(ox, oy),
                    rect.bottomRight() + QPointF(ox, oy),
                    rect.bottomRight(),
                    rect.bottomLeft() + QPointF(ox, oy),
                    rect.bottomLeft(),
                ]
            )
            painter.setBrush(QColor(color.red(), color.green(), color.blue(), 46))
            painter.drawPolygon(side)

            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            hi = QColor(255, 255, 255)
            hi.setAlphaF(min(1.0, 0.42 * spec_scale))
            mid = QColor(color)
            mid.setAlphaF(0.36)
            lo = QColor(color)
            lo.setAlphaF(0.06)
            grad.setColorAt(0.0, hi)
            grad.setColorAt(0.48, mid)
            grad.setColorAt(1.0, lo)
            front = QPainterPath()
            front.addRoundedRect(rect, radius, radius)
            painter.setPen(QPen(QColor(255, 255, 255, min(255, int(94 * spec_scale))), 0.9))
            painter.setBrush(QBrush(grad))
            painter.drawPath(front)

            painter.save()
            painter.setClipPath(front)
            crown = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.center().y()))
            crown.setColorAt(0.0, QColor(255, 255, 255, min(255, int(88 * spec_scale))))
            crown.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.fillRect(rect, crown)
            facet_y = rect.top() + size * 0.28
            painter.setPen(QPen(QColor(255, 255, 255, min(255, int(70 * spec_scale))), 0.8))
            painter.drawLine(
                QPointF(rect.left() + radius * 0.5, facet_y),
                QPointF(rect.right() - radius * 0.5, facet_y),
            )
            painter.restore()
            painter.restore()
        painter.restore()

    def _paint_crystal(self, painter: QPainter, phase: float) -> None:
        """A faceted crystal gem drifting beside the hero card grid."""
        if self.width() < 560 or self.height() < 420:
            return
        gem = art_pixmap(CRYSTAL_PRISM)
        if gem.isNull():
            return
        w, h = float(self.width()), float(self.height())
        px, py = self._parallax
        size = max(34.0, min(w, h) * 0.060)
        cx = w * 0.845 + px * size * 0.35 + math.sin(phase * 0.35) * 8.0
        cy = h * 0.235 + py * size * 0.25 + math.sin(phase * 0.6 + 1.1) * 9.0
        spin = math.sin(phase * 0.42) * 12.0
        paint_centered_pixmap(painter, cx, cy, size, gem, rotation=spin, opacity=0.92)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        if self._ambient_enabled:
            stage_parallax = self._parallax if self._animated else (0.0, 0.0)
            paint_ambient(
                painter,
                self.rect(),
                self._theme_name,
                phase=self._phase,
                parallax=stage_parallax,
                intensity=self._depth_scale,
            )
            if self._animated:
                self._paint_shards(painter, self._phase)
                self._paint_crystal(painter, self._phase)
        else:
            flat = str(self._tokens.get("editor_bg") or self._tokens.get("bg") or "#121316")
            painter.fillRect(self.rect(), QColor(flat))
        painter.end()
