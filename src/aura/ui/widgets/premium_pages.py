"""Premium 3D page surfaces for the KALI workspace pages.

Shared building blocks for full-page views (Settings, Local Models, Session
History): an animated aurora hero with an extruded glass emblem, gradient
display titles, sculpted glass section cards, stat pills and a card painter
for session rows. Every animation stops when hidden or when the caller turns
it off for reduced motion (``set_animated(False)``).
"""
from __future__ import annotations

import math
from typing import Any

from aura.ui.motion import decorative_update
from aura.ui.qt import (
    QBrush,
    QColor,
    QCursor,
    QEasingCurve,
    QElapsedTimer,
    QEvent,
    QFont,
    QFontMetrics,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QPolygonF,
    QPushButton,
    QRadialGradient,
    QRectF,
    QSize,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    Qt,
    QTimer,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.paint_utils import aurora as _aurora
from aura.ui.theme.tokens import active_theme_name, active_tokens
from aura.ui.widgets.art_assets import room_art_for
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.sidebar_3d import (
    is_light_tokens,
    mix,
    paint_glass_slab,
    qcolor,
    rounded_path,
    with_alpha,
)

_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")

# Item data roles the session-card delegate paints from.
TITLE_ROLE = int(Qt.ItemDataRole.UserRole) + 1
META_ROLE = int(Qt.ItemDataRole.UserRole) + 2
FLAGS_ROLE = int(Qt.ItemDataRole.UserRole) + 3
SELECTABLE_ROLE = int(Qt.ItemDataRole.UserRole) + 4
SELECTED_ROLE = int(Qt.ItemDataRole.UserRole) + 5


def _tint(value: str, alpha: int) -> QColor:
    color = QColor(value)
    color.setAlpha(max(0, min(255, int(alpha))))
    return color


class AuroraEmblem(QWidget):
    """Extruded glass badge with an icon, orbit ring and moving glint.

    The same recipe as the welcome ``HoloMark`` — halo, tilted orbit, ground
    shadow, extruded side face and a lit front face — but icon-driven so each
    page can carry its own identity.
    """

    def __init__(
        self,
        icon_name: str = "models",
        tokens: dict[str, Any] | None = None,
        size: int = 64,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._icon_name = icon_name
        self._tokens = dict(tokens or {})
        self._size = int(size)
        self._animated = True
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or active_tokens())
        self.update()

    def set_icon_name(self, icon_name: str) -> None:
        if icon_name != self._icon_name:
            self._icon_name = icon_name
            self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if self._animated and self.isVisible():
            self._clock.restart()
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._clock.restart()
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        if decorative_update(self):
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        tokens = self._tokens or active_tokens()
        aurora = _aurora(tokens)
        light = is_light_tokens(tokens)
        phase = self._phase
        pulse = 0.5 + 0.5 * math.sin(phase * 1.25 if self._animated else 0.6)

        halo = QRadialGradient(QPointF(cx, cy), w * 0.56)
        hc = QColor(aurora[1])
        hc.setAlphaF(0.24 + 0.10 * pulse)
        hm = QColor(aurora[0])
        hm.setAlphaF(0.11 + 0.05 * pulse)
        he = QColor(aurora[2])
        he.setAlphaF(0.0)
        halo.setColorAt(0.0, hc)
        halo.setColorAt(0.55, hm)
        halo.setColorAt(1.0, he)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(cx, cy), w * 0.56, w * 0.56)

        side = w * 0.56
        depth = max(2.2, w * 0.075)
        radius = w * 0.18
        body = QRectF(cx - side / 2.0, cy - side / 2.0 - depth * 0.35, side, side)

        if w >= 48.0:
            painter.save()
            painter.translate(cx, cy + depth * 0.15)
            painter.rotate(-16.0 + 5.0 * math.sin(phase * 0.45))
            orbit = QRectF(-side * 1.30, -side * 0.40, side * 2.60, side * 0.80)
            ring = QColor(aurora[2])
            ring.setAlphaF(0.42 if not light else 0.55)
            painter.setPen(QPen(ring, 1.1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(orbit)
            moon_angle = phase * 0.75 + 0.8
            moon = QColor("#ffffff")
            moon.setAlphaF(0.92)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(moon)
            painter.drawEllipse(
                QPointF(math.cos(moon_angle) * side * 1.30, math.sin(moon_angle) * side * 0.40),
                1.9,
                1.9,
            )
            painter.restore()

        shadow = QRadialGradient(QPointF(cx, body.bottom() + depth * 0.95), side * 0.66)
        shadow.setColorAt(0.0, QColor(0, 0, 0, 88 if not light else 34))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow)
        painter.drawEllipse(QPointF(cx, body.bottom() + depth * 0.95), side * 0.66, depth * 1.6)

        side_grad = QLinearGradient(body.topLeft(), body.bottomRight())
        side_grad.setColorAt(0.0, QColor(aurora[0]).darker(158))
        side_grad.setColorAt(0.55, QColor(aurora[1]).darker(175))
        side_grad.setColorAt(1.0, QColor(aurora[2]).darker(190))
        extrude = QPainterPath()
        extrude.addRoundedRect(body.translated(depth, depth), radius, radius)
        painter.setBrush(QBrush(side_grad))
        painter.setPen(QPen(QColor(0, 0, 0, 36), 0.8))
        painter.drawPath(extrude)

        front = QPainterPath()
        front.addRoundedRect(body, radius, radius)
        face = QLinearGradient(body.topLeft(), body.bottomRight())
        face.setColorAt(0.0, QColor(aurora[0]).lighter(158))
        face.setColorAt(0.44, QColor(aurora[0]))
        face.setColorAt(0.76, QColor(aurora[1]))
        face.setColorAt(1.0, QColor(aurora[2]).darker(112))
        painter.setBrush(QBrush(face))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(front)

        painter.save()
        painter.setClipPath(front)
        crown = QLinearGradient(body.topLeft(), QPointF(body.left(), body.center().y()))
        crown.setColorAt(0.0, QColor(255, 255, 255, 100 if not light else 140))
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
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 58))
        painter.drawPolygon(band)
        painter.restore()

        painter.setPen(QPen(QColor(255, 255, 255, 96 if not light else 160), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(front)

        icon_size = max(14, int(side * 0.52))
        icon = ui_icon(self._icon_name, "#ffffff", size=icon_size)
        if not icon.isNull():
            inner = body.adjusted(0.0, -1.0, 0.0, -1.0)
            icon.paint(
                painter,
                inner.toRect(),
                Qt.AlignmentFlag.AlignCenter,
            )
        painter.end()


class GradientTextLabel(QLabel):
    """Display label whose text is filled with the palette aurora gradient."""

    def __init__(
        self,
        text: str = "",
        tokens: dict[str, Any] | None = None,
        pixel_size: int = 26,
        align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._tokens = dict(tokens or {})
        self._align = align
        self._glow = QColor(255, 255, 255, 0)
        self._animated = False
        self._phase = 0.0
        self._shimmer_timer = QTimer(self)
        self._shimmer_timer.setInterval(80)
        self._shimmer_timer.timeout.connect(self._tick_shimmer)
        font = QFont("Plus Jakarta Sans")
        font.setPixelSize(pixel_size)
        font.setWeight(QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        self.setFont(font)
        self._wrap_cache: dict[tuple[int, str, str], list[str]] = {}
        self._metrics_cache: QFontMetrics | None = None
        self._metrics_key = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or active_tokens())
        self.update()

    def set_animated(self, on: bool) -> None:
        """Let a slow specular highlight drift across the gradient fill."""
        self._animated = bool(on)
        if self._animated and self.isVisible():
            self._shimmer_timer.start()
        else:
            self._shimmer_timer.stop()
            self._phase = 0.0
        self.update()

    def _tick_shimmer(self) -> None:
        self._phase += 0.09
        if decorative_update(self):
            self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._shimmer_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._shimmer_timer.stop()

    def setText(self, text: str) -> None:  # noqa: N802 (Qt API)
        super().setText(text)
        self.updateGeometry()
        self.update()

    def _wrap_lines(self, metrics: QFontMetrics, text: str, width: int) -> list[str]:
        lines: list[str] = []
        current = ""
        for word in text.split():
            trial = word if not current else f"{current} {word}"
            if not current or metrics.horizontalAdvance(trial) <= width:
                current = trial
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines or [text]

    def setWordWrap(self, on: bool) -> None:  # noqa: N802 (Qt API)
        super().setWordWrap(on)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(bool(on))
        self.setSizePolicy(policy)
        self.updateGeometry()

    def _font_metrics(self) -> QFontMetrics:
        key = self.font().key()
        if self._metrics_cache is None or self._metrics_key != key:
            self._metrics_cache = QFontMetrics(self.font())
            self._metrics_key = key
        return self._metrics_cache

    def _lines_for_width(self, width: int) -> list[str]:
        key = (max(16, int(width)), self.text(), self.font().key())
        cached = self._wrap_cache.get(key)
        if cached is not None:
            return cached
        lines = self._wrap_lines(self._font_metrics(), key[1], key[0])
        if len(self._wrap_cache) > 32:
            self._wrap_cache.clear()
        self._wrap_cache[key] = lines
        return lines

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt API)
        metrics = self._font_metrics()
        if not self.wordWrap():
            return metrics.height() + 6
        lines = self._lines_for_width(width)
        return metrics.height() * max(1, len(lines)) + 6

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        metrics = self._font_metrics()
        if self.wordWrap():
            width = self.width() if self.width() > 32 else 220
            return QSize(width, self.heightForWidth(width))
        return QSize(metrics.horizontalAdvance(self.text()) + 18, metrics.height() + 6)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        if self.wordWrap():
            return QSize(48, self._font_metrics().height() + 6)
        return QSize(min(48, self.sizeHint().width()), self.sizeHint().height())

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        text = self.text()
        if not text:
            painter.end()
            return
        tokens = self._tokens or active_tokens()
        aurora = _aurora(tokens)
        light = is_light_tokens(tokens)
        base = qcolor(tokens.get("text"), "#e8e9ee")
        accent = qcolor(tokens.get("accent"), aurora[1])
        accent_soft = qcolor(tokens.get("accent_soft"), aurora[0])
        rect = self.contentsRect()
        metrics = self._font_metrics()
        if self.wordWrap():
            lines = self._lines_for_width(rect.width())
        else:
            lines = [metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(8, rect.width()))]
        line_h = metrics.height()
        top = rect.center().y() - (line_h * len(lines)) / 2.0
        centered = bool(self._align & Qt.AlignmentFlag.AlignHCenter)
        right = bool(self._align & Qt.AlignmentFlag.AlignRight)
        painter.setFont(self.font())
        if self._glow.alpha() > 0:
            glow_path = QPainterPath()
            for index, line in enumerate(lines):
                lw = metrics.horizontalAdvance(line)
                if centered:
                    lx = rect.left() + max(0.0, (rect.width() - lw) / 2.0)
                elif right:
                    lx = rect.right() - lw
                else:
                    lx = rect.left()
                baseline = top + index * line_h + metrics.ascent()
                glow_path.addText(QPointF(lx + 1.0, baseline), self.font(), line)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(with_alpha(self._glow, self._glow.alphaF() * 0.5))
            painter.drawPath(glow_path)
        for index, line in enumerate(lines):
            width = min(float(rect.width()), float(metrics.horizontalAdvance(line)) + 2.0)
            if centered:
                start_x = rect.left() + max(0.0, (rect.width() - width) / 2.0)
            elif right:
                start_x = rect.right() - width
            else:
                start_x = float(rect.left())
            gradient = QLinearGradient(QPointF(start_x, 0.0), QPointF(start_x + width, 0.0))
            if light:
                gradient.setColorAt(0.0, mix(base, accent, 0.04))
                gradient.setColorAt(0.55, accent)
                gradient.setColorAt(1.0, mix(qcolor(aurora[1], aurora[0]), accent, 0.35).darker(118))
            else:
                gradient.setColorAt(0.0, QColor("#ffffff"))
                gradient.setColorAt(0.52, mix(base, accent_soft, 0.55))
                gradient.setColorAt(1.0, mix(accent_soft, qcolor(aurora[2]), 0.62))
            if self._animated:
                spot = 0.5 + 0.34 * math.sin(self._phase)
                gradient.setColorAt(spot, QColor("#ffffff") if not light else mix(accent_soft, QColor("#ffffff"), 0.55))
            painter.setPen(QPen(QBrush(gradient), 1.0))
            baseline = top + index * line_h + metrics.ascent()
            painter.drawText(QPointF(start_x, baseline), line)
        painter.end()


class DepthButton(QPushButton):
    """Raised glass call-to-action with hover lift, sheen and press depth."""

    def __init__(
        self,
        text: str = "",
        variant: str = "primary",
        tokens: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setObjectName("depthButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMinimumHeight(32)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._tokens = dict(tokens or {})
        self._variant = "primary" if variant == "primary" else "secondary"
        self._animated = True
        self._hover = 0.0
        self._press = 0.0
        self._sheen: float | None = None
        self._pulse = False
        self._phase = 0.0
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(66)
        self._pulse_timer.timeout.connect(self._tick_pulse)
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover)
        self._press_anim = QVariantAnimation(self)
        self._press_anim.setDuration(110)
        self._press_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._press_anim.valueChanged.connect(self._on_press)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(460)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen)
        self._sheen_anim.finished.connect(self._clear_sheen)
        self.pressed.connect(lambda: self._animate_press(1.0))
        self.released.connect(lambda: self._animate_press(0.0))

    def set_pulse(self, on: bool) -> None:
        """Slowly glow the button to invite the primary action."""
        on = bool(on)
        if on == self._pulse:
            return
        self._pulse = on
        if on and self._animated and self.isVisible():
            self._pulse_timer.start()
        else:
            self._pulse_timer.stop()
            self._phase = 0.0
        self.update()

    def _tick_pulse(self) -> None:
        self._phase += 0.12
        if decorative_update(self):
            self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._pulse and self._animated:
            self._pulse_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._pulse_timer.stop()

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if not self._animated:
            self._hover_anim.stop()
            self._press_anim.stop()
            self._sheen_anim.stop()
            self._pulse_timer.stop()
            self._hover = 0.0
            self._press = 0.0
            self._sheen = None
            self.update()
        elif self._pulse and self.isVisible():
            self._pulse_timer.start()

    def _on_hover(self, value) -> None:
        self._hover = max(0.0, min(1.0, float(value)))
        self.update()

    def _on_press(self, value) -> None:
        self._press = max(0.0, min(1.0, float(value)))
        self.update()

    def _on_sheen(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def _clear_sheen(self) -> None:
        self._sheen = None
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        if not self._animated:
            self._hover = target
            self.update()
            return
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def _animate_press(self, target: float) -> None:
        self._press_anim.stop()
        if not self._animated:
            self._press = target
            self.update()
            return
        self._press_anim.setStartValue(self._press)
        self._press_anim.setEndValue(target)
        self._press_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().enterEvent(event)
        self._animate_hover(1.0)
        if self._animated:
            self._sheen = 0.0
            self._sheen_anim.stop()
            self._sheen_anim.start()

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().leaveEvent(event)
        self._animate_hover(0.0)
        self._sheen_anim.stop()
        self._sheen = None

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        metrics = QFontMetrics(self.font())
        return QSize(metrics.horizontalAdvance(self.text()) + 38, max(32, metrics.height() + 15))

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = self._tokens or active_tokens()
        light = is_light_tokens(tokens)
        accent = qcolor(tokens.get("accent"), "#7c6cff")
        accent_soft = qcolor(tokens.get("accent_soft"), accent)
        accent_strong = qcolor(tokens.get("accent_strong"), accent.darker(122))
        primary_fg = qcolor(tokens.get("primary_fg"), "#ffffff")
        text = qcolor(tokens.get("text"), "#e8e9ee")
        surface = qcolor(tokens.get("surface"), "#191a1f")
        hover = self._hover
        press = self._press
        enabled = self.isEnabled()
        primary = self._variant == "primary"

        lift = (hover * 1.6 - press * 1.4) if enabled else 0.0
        body = QRectF(1.0, 1.5, float(self.width()) - 2.0, float(self.height()) - 5.0)
        radius = 10.0
        painter.save()
        painter.translate(0.0, -lift)
        body_path = QPainterPath()
        body_path.addRoundedRect(body, radius, radius)

        # Ground shadow: deepens as the button lifts.
        shadow = QColor(4, 8, 22) if light else QColor(0, 0, 0)
        for step, spread in enumerate((3.0, 1.6)):
            alpha = (0.10 if light else 0.26) * (0.65 + 0.5 * hover) * (1.0 - step * 0.28)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(with_alpha(shadow, alpha))
            painter.drawRoundedRect(body.translated(0.0, spread + lift * 0.4), radius, radius)
        if self._pulse and enabled and primary:
            beat = 0.5 + 0.5 * math.sin(self._phase * 1.9)
            glow = QColor(accent_soft)
            glow.setAlphaF(0.16 + 0.20 * beat)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(glow, 1.8 + 1.4 * beat))
            painter.drawRoundedRect(
                body.adjusted(-1.5 - beat * 2.0, -1.5 - beat * 2.0, 1.5 + beat * 2.0, 1.5 + beat * 2.0),
                radius + 2.0,
                radius + 2.0,
            )

        if primary:
            top = mix(accent_soft, QColor("#ffffff"), 0.16 if not light else 0.05)
            mid = accent
            bottom = mix(accent, accent_strong, 0.72)
            fill = QLinearGradient(body.topLeft(), body.bottomLeft())
            fill.setColorAt(0.0, top)
            fill.setColorAt(0.48, mid)
            fill.setColorAt(1.0, bottom)
            label = primary_fg
        else:
            top_c = surface.lighter(126) if not light else QColor(255, 255, 255, 224)
            bottom_c = surface.darker(112) if not light else QColor(238, 242, 250, 205)
            if not light:
                top_c.setAlpha(228)
                bottom_c.setAlpha(196)
            fill = QLinearGradient(body.topLeft(), body.bottomLeft())
            fill.setColorAt(0.0, top_c)
            fill.setColorAt(1.0, bottom_c)
            label = text
        if not enabled:
            painter.setOpacity(0.5)
        painter.setBrush(QBrush(fill))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(body_path)

        # Specular sheen band on hover.
        if self._sheen is not None:
            x = body.left() - body.width() * 0.4 + self._sheen * body.width() * 1.8
            band = QPolygonF(
                [
                    QPointF(x, body.top()),
                    QPointF(x + body.width() * 0.24, body.top()),
                    QPointF(x + body.width() * 0.10, body.bottom()),
                    QPointF(x - body.width() * 0.14, body.bottom()),
                ]
            )
            painter.save()
            painter.setClipPath(body_path)
            band_color = QColor(255, 255, 255, 82 if not primary else 64)
            painter.setBrush(band_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(band)
            painter.restore()

        # Lit top lip and rim.
        rim = with_alpha(QColor("#ffffff"), 0.34 + 0.22 * hover) if primary else with_alpha(
            accent if hover > 0.01 else qcolor(tokens.get("border", "#3a3d4a")),
            0.30 + 0.55 * hover,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(rim, 1.0 + 0.4 * hover))
        painter.drawPath(body_path)
        lip = QLinearGradient(body.topLeft(), body.topRight())
        lip_color = QColor("#ffffff")
        lip.setColorAt(0.0, with_alpha(lip_color, 0.05 + 0.25 * hover))
        lip.setColorAt(0.5, with_alpha(lip_color, 0.42 + 0.35 * hover))
        lip.setColorAt(1.0, with_alpha(lip_color, 0.05 + 0.25 * hover))
        painter.setPen(QPen(QBrush(lip), 1.0))
        painter.drawLine(
            QPointF(body.left() + radius, body.top() + 1.0),
            QPointF(body.right() - radius, body.top() + 1.0),
        )

        if hover > 0.01 and enabled:
            glow = QRadialGradient(body.center(), body.width() * 0.7)
            glow.setColorAt(0.0, with_alpha(QColor("#ffffff"), 0.14 * hover))
            glow.setColorAt(1.0, with_alpha(QColor("#ffffff"), 0.0))
            painter.save()
            painter.setClipPath(body_path)
            painter.setBrush(QBrush(glow))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(body)
            painter.restore()

        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(label)
        painter.drawText(
            body.adjusted(10.0, 0.0, -10.0, 0.0),
            int(Qt.AlignmentFlag.AlignCenter),
            self.text(),
        )
        painter.restore()

        if self.hasFocus():
            focus = qcolor(accent_soft if not light else accent, "#8aabf9")
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(with_alpha(focus, 0.9), 1.4))
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -3.0), radius + 1.0, radius + 1.0
            )
        painter.end()


class PageHeader(QWidget):
    """Animated aurora hero for full-page workspace views.

    Keeps the legacy ``pageTitle`` / ``pageSubtitle`` / ``pageHeader`` names and
    the ``title_label`` / ``subtitle_label`` / ``actions_layout`` API so pages
    and tests that drive the header keep working.
    """

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        parent: QWidget | None = None,
        icon: str = "models",
        compact: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("pageHeader")
        self._compact = bool(compact)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self._tokens = dict(active_tokens())
        self._phase = 0.0
        self._px = 0.0
        self._py = 0.0
        self._animated = True
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

        layout = QHBoxLayout(self)
        if self._compact:
            layout.setContentsMargins(14, 12, 14, 12)
            layout.setSpacing(12)
        else:
            layout.setContentsMargins(22, 18, 22, 18)
            layout.setSpacing(16)
        self.emblem = AuroraEmblem(icon, self._tokens, size=44 if self._compact else 64, parent=self)
        layout.addWidget(self.emblem, 0, Qt.AlignmentFlag.AlignVCenter)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        self.title_label = GradientTextLabel(
            title, self._tokens, pixel_size=21 if self._compact else 27, parent=self
        )
        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setObjectName("pageSubtitle")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        text_layout.addWidget(self.title_label)
        text_layout.addWidget(self.subtitle_label)
        layout.addLayout(text_layout, 1)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions_layout.setSpacing(8)
        layout.addLayout(self.actions_layout)
        self.setMinimumHeight(80 if self._compact else 104)

    # -- API ---------------------------------------------------------------
    def add_action(self, widget: QWidget) -> QWidget:
        self.actions_layout.addWidget(widget)
        return widget

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    def apply_tokens(self, tokens: dict[str, Any] | None, animated: bool | None = None) -> None:
        self._tokens = dict(tokens or active_tokens())
        self.title_label.set_tokens(self._tokens)
        self.emblem.set_tokens(self._tokens)
        if animated is not None:
            self.set_animated(animated)
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        self.emblem.set_animated(self._animated)
        if self._animated and self.isVisible():
            self._clock.restart()
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    # -- events ------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._clock.restart()
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        w = max(1, self.width())
        h = max(1, self.height())
        self._px = (event.position().x() / w) * 2.0 - 1.0
        self._py = (event.position().y() / h) * 2.0 - 1.0
        self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._px = 0.0
        self._py = 0.0
        self.update()
        super().leaveEvent(event)

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        if decorative_update(self):
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        tokens = self._tokens or active_tokens()
        light = is_light_tokens(tokens)
        aurora = _aurora(tokens)
        phase = self._phase if self._animated else 1.4

        body = paint_glass_slab(painter, self.rect(), tokens, radius=18.0, lift=0.35)

        painter.save()
        path = rounded_path(body, 18.0)
        painter.setClipPath(path)

        # Cinematic room plate: generated 3D artwork drifting inside the
        # clipped header glass, following the pointer on a shallow parallax.
        plate = room_art_for(active_theme_name())
        if not plate.isNull():
            span_w = body.width() * 1.10
            span_h = body.height() * 1.16
            plate_ratio = plate.width() / max(1.0, plate.height())
            box_ratio = span_w / max(1.0, span_h)
            if plate_ratio > box_ratio:
                draw_h = span_h
                draw_w = draw_h * plate_ratio
            else:
                draw_w = span_w
                draw_h = draw_w / plate_ratio
            drift_x = math.sin(phase * 0.12) * body.width() * 0.012 + self._px * body.width() * 0.016
            drift_y = math.cos(phase * 0.09) * body.height() * 0.06 + self._py * body.height() * 0.10
            dx = body.left() + (body.width() - draw_w) / 2.0 + drift_x
            dy = body.top() + (body.height() - draw_h) / 2.0 + drift_y
            painter.save()
            painter.setOpacity(0.40 if not light else 0.34)
            painter.drawPixmap(
                QRectF(dx, dy, draw_w, draw_h),
                plate,
                QRectF(plate.rect()),
            )
            painter.restore()

        # Aurora wash: violet behind the emblem, cyan veil on the right.
        glow_c = QPointF(body.left() + body.height() * 0.62, body.center().y())
        wash = QRadialGradient(glow_c, body.height() * 1.5)
        wash.setColorAt(0.0, _tint(aurora[1], int(72 if not light else 46)))
        wash.setColorAt(0.5, _tint(aurora[0], int(34 if not light else 24)))
        wash.setColorAt(1.0, _tint(aurora[0], 0))
        painter.fillRect(body, QBrush(wash))

        far = QPointF(body.right() - body.width() * 0.12, body.top())
        veil = QRadialGradient(far, body.width() * 0.42)
        veil.setColorAt(0.0, _tint(aurora[2], int(38 if not light else 26)))
        veil.setColorAt(1.0, _tint(aurora[2], 0))
        painter.fillRect(body, QBrush(veil))

        # Slow parallax: the aurora lights slide a few pixels with the pointer.
        if abs(self._px) > 0.01 or abs(self._py) > 0.01:
            halo = QRadialGradient(
                QPointF(
                    body.right() - body.width() * (0.28 + 0.05 * self._px),
                    body.bottom() - body.height() * (0.18 + 0.08 * self._py),
                ),
                body.height() * 0.8,
            )
            halo.setColorAt(0.0, _tint(aurora[0], int(36 if not light else 22)))
            halo.setColorAt(1.0, _tint(aurora[0], 0))
            painter.fillRect(body, QBrush(halo))

        # Perspective floor — a handful of lines receding to a vanishing point.
        vp = QPointF(body.left() + body.width() * (0.74 - 0.03 * self._px), body.bottom() - body.height() * 0.40)
        floor_pen = QPen(
            QColor(255, 255, 255, 16 if not light else 22),
            1.0,
        )
        painter.setPen(floor_pen)
        for i in range(-2, 5):
            x = body.left() + body.width() * (i / 4.0)
            painter.drawLine(QPointF(x, body.bottom() + 2.0), vp)
        for j in range(1, 3):
            y = body.bottom() - body.height() * (0.08 * j)
            painter.drawLine(QPointF(body.left(), y), QPointF(body.right(), y))

        # Diagonal specular pass, one every ~12 s.
        sweep = ((phase + 2.0) / 12.0) % 1.0
        band_w = max(120.0, body.width() * 0.16)
        x = body.left() - band_w + sweep * (body.width() + band_w * 2.0)
        band = QPolygonF(
            [
                QPointF(x, body.top()),
                QPointF(x + band_w, body.top()),
                QPointF(x + band_w + body.height() * 0.6, body.bottom()),
                QPointF(x + body.height() * 0.6, body.bottom()),
            ]
        )
        band_grad = QLinearGradient(QPointF(x, 0), QPointF(x + band_w + body.height() * 0.6, 0))
        band_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        band_grad.setColorAt(0.5, QColor(255, 255, 255, 22 if not light else 40))
        band_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(band_grad))
        painter.drawPolygon(band)

        # Lit trailing underline under the title block.
        accent = qcolor(tokens.get("accent"), aurora[1])
        line_x = body.left() + 96.0
        line_len = min(240.0, body.width() * 0.42)
        line_y = body.bottom() - 1.6
        underline = QLinearGradient(line_x, line_y, line_x + line_len, line_y)
        underline.setColorAt(0.0, with_alpha(accent, 0.0))
        underline.setColorAt(0.25, with_alpha(accent, 0.68))
        underline.setColorAt(0.75, with_alpha(qcolor(aurora[2]), 0.5))
        underline.setColorAt(1.0, with_alpha(qcolor(aurora[2]), 0.0))
        painter.setPen(QPen(QBrush(underline), 1.6))
        painter.drawLine(QPointF(line_x, line_y), QPointF(line_x + line_len, line_y))
        painter.restore()
        painter.end()


class GlassSection(QFrame):
    """Sculpted glass card with an extruded icon tile, title and body slot.

    Hovering anywhere inside the card eases a 2 px lift and fires a single
    light sweep across the glass, so sections feel physical without moving
    the controls inside them.
    """

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        icon: str = "settings",
        tokens: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("glassSection")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._tokens = dict(tokens or {})
        self._motion = True
        self._hover = 0.0
        self._sheen: float | None = None
        self._spot = (0.5, 0.25)
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(520)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)
        self.badge = AuroraEmblem(icon, self._tokens, size=42, parent=self)
        self.badge.set_animated(False)
        header.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("glassSectionTitle")
        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setObjectName("glassSectionSubtitle")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.subtitle_label)
        header.addLayout(text_col, 1)
        self.header_layout = header
        outer.addLayout(header)

        self.body_layout = QVBoxLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(8)
        outer.addLayout(self.body_layout)

        if not title:
            self.badge.setVisible(False)
            self.title_label.setVisible(False)

    # -- API ---------------------------------------------------------------
    def add_widget(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body_layout.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout) -> Any:
        self.body_layout.addLayout(layout)
        return layout

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or {})
        self.badge.set_tokens(self._tokens)
        self.update()

    def set_motion_enabled(self, on: bool) -> None:
        self._motion = bool(on)
        if not self._motion:
            self._hover_anim.stop()
            self._sheen_anim.stop()
            self._hover = 0.0
            self._sheen = None
            self.update()

    # -- hover tracking ----------------------------------------------------
    def childEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().childEvent(event)
        if event.type() == QEvent.Type.ChildAdded:
            child = event.child()
            if child is not None and child.isWidgetType():
                child.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt API)
        et = event.type()
        if et == QEvent.Type.Enter:
            self._set_hover(True)
        elif et == QEvent.Type.MouseMove:
            try:
                pos = self.mapFromGlobal(event.globalPosition().toPoint())
                w = max(1, self.width())
                h = max(1, self.height())
                self._spot = (max(0.0, min(1.0, pos.x() / w)), max(0.0, min(1.0, pos.y() / h)))
                self.update()
            except Exception:
                pass
        elif et == QEvent.Type.Leave:
            if not self.rect().contains(self.mapFromGlobal(QCursor.pos())):
                self._set_hover(False)
        return super().eventFilter(watched, event)

    def _set_hover(self, hovering: bool) -> None:
        if not self._motion:
            self._hover = 1.0 if hovering else 0.0
            self.update()
            return
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(1.0 if hovering else 0.0)
        self._hover_anim.start()
        if hovering:
            self._sheen = 0.0
            self._sheen_anim.stop()
            self._sheen_anim.start()

    def _on_hover_value(self, value: Any) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value: Any) -> None:
        self._sheen = float(value)
        self.update()

    def _clear_sheen(self) -> None:
        if self._hover <= 0.01:
            self._sheen = None
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        tokens = self._tokens or active_tokens()
        light = is_light_tokens(tokens)
        aurora = _aurora(tokens)
        lift = 0.18 + 0.32 * self._hover
        body = paint_glass_slab(
            painter,
            self.rect(),
            tokens,
            radius=16.0,
            lift=lift,
            sheen=self._sheen,
            glow=self._hover * 0.45,
        )
        painter.save()
        painter.setClipPath(rounded_path(body, 16.0))
        shine = QRadialGradient(QPointF(body.left(), body.top()), body.width() * 0.6)
        shine.setColorAt(0.0, _tint(aurora[1], int((30 if not light else 18) + 26 * self._hover)))
        shine.setColorAt(1.0, _tint(aurora[1], 0))
        painter.fillRect(body, QBrush(shine))

        # Cursor-tracked specular: a soft glass highlight that follows hover.
        if self._hover > 0.01:
            sx = body.left() + self._spot[0] * body.width()
            sy = body.top() + self._spot[1] * body.height()
            spot_r = max(120.0, min(body.width(), body.height()) * 0.85)
            spot = QRadialGradient(QPointF(sx, sy), spot_r)
            core = 255 if light else 236
            tint_c = QColor(aurora[2] if not light else aurora[1])
            mix_c = QColor(
                int(tint_c.red() * 0.45 + core * 0.55),
                int(tint_c.green() * 0.45 + core * 0.55),
                int(tint_c.blue() * 0.45 + core * 0.55),
            )
            mix_c.setAlpha(int((34 if light else 46) * self._hover))
            spot.setColorAt(0.0, mix_c)
            spot.setColorAt(0.45, _tint(aurora[2], int(18 * self._hover)))
            spot.setColorAt(1.0, _tint(aurora[2], 0))
            painter.fillRect(body, QBrush(spot))
        painter.restore()
        painter.end()


class StatPill(QWidget):
    """Compact glass stat tile (value + caption) for page summary rows."""

    def __init__(
        self,
        label: str,
        value: str = "0",
        accent: str = "",
        tokens: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("statPill")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedHeight(58)
        self.setMinimumWidth(132)
        self._label = label
        self._value = str(value)
        self._accent = accent
        self._tokens = dict(tokens or {})
        self._hover = 0.0
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _on_hover_value(self, value: Any) -> None:
        self._hover = float(value)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def set_value(self, value: Any) -> None:
        text = str(value)
        if text != self._value:
            self._value = text
            self.update()

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or active_tokens())
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        font = QFont("Plus Jakarta Sans")
        font.setPixelSize(12)
        width = QFontMetrics(font).horizontalAdvance(self._label) + 76
        return QSize(max(132, width), 58)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        tokens = self._tokens or active_tokens()
        aurora = _aurora(tokens)
        accent = qcolor(self._accent or tokens.get("accent"), aurora[1])
        body = paint_glass_slab(
            painter,
            self.rect(),
            tokens,
            radius=13.0,
            lift=0.1 + 0.35 * self._hover,
            glow=0.25 + 0.5 * self._hover,
        )

        dot = QRectF(body.left() + 12.0, body.top() + 14.0, 6.0, max(8.0, body.height() - 28.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(with_alpha(accent, 0.28))
        painter.drawRoundedRect(dot.adjusted(-3.0, -3.0, 3.0, 3.0), 5.0, 5.0)
        painter.setBrush(accent)
        painter.drawRoundedRect(dot, 3.0, 3.0)

        value_font = QFont("Plus Jakarta Sans")
        value_font.setPixelSize(18)
        value_font.setWeight(QFont.Weight.DemiBold)
        caption_font = QFont("Plus Jakarta Sans")
        caption_font.setPixelSize(10)
        caption_font.setWeight(QFont.Weight.DemiBold)
        caption_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.7)

        text_left = body.left() + 28.0
        painter.setFont(caption_font)
        painter.setPen(qcolor(tokens.get("text_muted"), "#989aa3"))
        painter.drawText(
            QRectF(text_left, body.top() + 8.0, body.width() - 36.0, 16.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._label.upper(),
        )
        painter.setFont(value_font)
        painter.setPen(qcolor(tokens.get("text"), "#e8e9ee"))
        painter.drawText(
            QRectF(text_left, body.top() + 23.0, body.width() - 36.0, 26.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._value,
        )
        painter.end()


class EmptyStage(QWidget):
    """Animated empty-page stage: emblem, title, guidance and optional action."""

    def __init__(
        self,
        icon_name: str = "history",
        title: str = "",
        subtitle: str = "",
        tokens: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("emptyStage")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._tokens = dict(tokens or active_tokens())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(10)
        layout.addStretch(1)
        self.emblem = AuroraEmblem(icon_name, self._tokens, size=96, parent=self)
        layout.addWidget(self.emblem, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title = QLabel(title, self)
        self.title.setObjectName("emptyStageTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        layout.addWidget(self.title)
        self.subtitle = QLabel(subtitle, self)
        self.subtitle.setObjectName("emptyStageSubtitle")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)
        self.actions_layout = QHBoxLayout()
        self.actions_layout.setSpacing(8)
        self.actions_layout.addStretch(1)
        layout.addLayout(self.actions_layout)
        layout.addStretch(1)

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions_layout.addWidget(widget)
        self.actions_layout.addStretch(1)
        return widget

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or active_tokens())
        self.emblem.set_tokens(self._tokens)

    def set_animated(self, on: bool) -> None:
        self.emblem.set_animated(on)

    def set_content(self, title: str, subtitle: str = "", icon_name: str = "") -> None:
        if self.title.text() != title:
            self.title.setText(title)
        if self.subtitle.text() != subtitle:
            self.subtitle.setText(subtitle)
        if icon_name:
            self.emblem.set_icon_name(icon_name)


def _paint_icon_tile(
    painter: QPainter,
    tile: QRectF,
    tokens: dict[str, Any],
    icon_name: str,
    *,
    selected: bool = False,
) -> None:
    """Draw an extruded glass tile with a light glyph inside."""
    aurora = _aurora(tokens)
    accent = qcolor(tokens.get("accent"), aurora[1])
    depth = 3.0
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(with_alpha(accent, 0.30 if not selected else 0.45))
    painter.drawRoundedRect(tile.translated(depth * 0.6, depth).adjusted(-2.0, -2.0, 2.0, 2.0), 13.0, 13.0)
    face = QLinearGradient(tile.topLeft(), tile.bottomRight())
    face.setColorAt(0.0, qcolor(aurora[0]).lighter(140))
    face.setColorAt(0.55, qcolor(aurora[0]))
    face.setColorAt(1.0, qcolor(aurora[1]))
    painter.setBrush(QBrush(face))
    painter.drawRoundedRect(tile, 11.0, 11.0)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 70), 1.0))
    painter.drawRoundedRect(tile.adjusted(0.5, 0.5, -0.5, -0.5), 10.5, 10.5)
    icon = ui_icon(icon_name, "#ffffff", size=max(14, int(tile.height() * 0.46)))
    if not icon.isNull():
        icon.paint(painter, tile.toRect(), Qt.AlignmentFlag.AlignCenter)


class ModelRowDelegate(QStyledItemDelegate):
    """Paints an installed-model row as a raised glass card with a chip rail."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._row_height = 64

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt API)
        return QSize(int(option.rect.width()), self._row_height)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802 (Qt API)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        tokens = active_tokens()
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        rect = QRectF(option.rect).adjusted(2.0, 2.0, -2.0, -2.0)
        body = paint_glass_slab(
            painter,
            rect,
            tokens,
            radius=13.0,
            lift=1.0 if hovered else 0.0,
            active=selected,
            sheen=0.52 if hovered and not selected else None,
        )

        tile_side = 34.0
        tile = QRectF(body.left() + 12.0, body.center().y() - tile_side / 2.0, tile_side, tile_side)
        _paint_icon_tile(painter, tile, tokens, "models", selected=selected)

        raw = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        parts = [piece.strip() for piece in raw.split("  ") if piece.strip()]
        title = parts[0] if parts else "Model"
        detail = "  ·  ".join(parts[1:]) if len(parts) > 1 else ""

        text_left = tile.right() + 12.0
        width = max(40.0, body.right() - 14.0 - text_left)
        title_font = QFont("Plus Jakarta Sans")
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(qcolor(tokens.get("text"), "#e8e9ee"))
        elided = QFontMetrics(title_font).elidedText(title, Qt.TextElideMode.ElideRight, int(width))
        painter.drawText(
            QRectF(text_left, body.top() + 9.0, width, 20.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided,
        )
        if detail:
            detail_font = QFont("Plus Jakarta Sans")
            detail_font.setPixelSize(10)
            painter.setFont(detail_font)
            painter.setPen(qcolor(tokens.get("text_muted"), "#989aa3"))
            elided_detail = QFontMetrics(detail_font).elidedText(detail, Qt.TextElideMode.ElideRight, int(width))
            painter.drawText(
                QRectF(text_left, body.top() + 29.0, width, 18.0),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                elided_detail,
            )
        painter.restore()


class GlassListDelegate(QStyledItemDelegate):
    """Paints plain text list rows as compact raised glass cards."""

    def __init__(self, parent: QWidget | None = None, row_height: int = 44) -> None:
        super().__init__(parent)
        self._row_height = int(row_height)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt API)
        return QSize(int(option.rect.width()), self._row_height)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802 (Qt API)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        tokens = active_tokens()
        aurora = _aurora(tokens)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        rect = QRectF(option.rect).adjusted(2.0, 2.0, -2.0, -2.0)
        body = paint_glass_slab(
            painter,
            rect,
            tokens,
            radius=11.0,
            lift=1.0 if hovered else 0.0,
            active=selected,
        )

        dot = QRectF(body.left() + 12.0, body.center().y() - 3.0, 6.0, 6.0)
        dot_color = qcolor(tokens.get("accent"), aurora[1]) if selected else qcolor(aurora[2])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(with_alpha(dot_color, 0.28))
        painter.drawEllipse(dot.adjusted(-3.0, -3.0, 3.0, 3.0))
        painter.setBrush(dot_color)
        painter.drawEllipse(dot)

        raw = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        font = QFont("Plus Jakarta Sans")
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(qcolor(tokens.get("text"), "#e8e9ee"))
        text_left = body.left() + 28.0
        width = max(24.0, body.right() - 12.0 - text_left)
        elided = QFontMetrics(font).elidedText(raw, Qt.TextElideMode.ElideRight, int(width))
        painter.drawText(
            QRectF(text_left, body.top(), width, body.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided,
        )
        painter.restore()


class HistoryShelf(QFrame):
    """Lit glass tray that holds the session cards as a physical shelf."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("historyShelf")
        self._tokens: dict = {}
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = self._tokens or active_tokens()
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        if rect.width() <= 8.0 or rect.height() <= 8.0:
            painter.end()
            return
        body = paint_glass_slab(
            painter,
            rect,
            tokens,
            radius=18.0,
            lift=0.0,
            active=False,
            glow=0.06,
        )
        aurora = _aurora(tokens)
        accent = qcolor(tokens.get("accent"), aurora[1])
        light = is_light_tokens(tokens)
        # Reflective shelf lip: a quiet accent wash along the front edge.
        grad = QLinearGradient(body.left(), body.bottom() - 18.0, body.left(), body.bottom())
        grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 24 if light else 32))
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(body, 18.0, 18.0)
        painter.setClipPath(clip)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRect(QRectF(body.left(), body.bottom() - 18.0, body.width(), 18.0))
        painter.restore()
        painter.end()


class SessionCardDelegate(QStyledItemDelegate):
    """Paints session rows as raised 3D glass cards with a lit icon tile."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._row_height = 84

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt API)
        return QSize(int(option.rect.width()), self._row_height)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802 (Qt API)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        tokens = active_tokens()
        aurora = _aurora(tokens)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        selectable = bool(index.data(SELECTABLE_ROLE))
        checked = selectable and bool(index.data(SELECTED_ROLE))
        rect = QRectF(option.rect).adjusted(2.0, 2.0, -2.0, -2.0)
        body = paint_glass_slab(
            painter,
            rect,
            tokens,
            radius=15.0,
            lift=1.0 if hovered else 0.0,
            active=selected or checked,
            sheen=0.52 if hovered and not selected else None,
        )

        text = qcolor(tokens.get("text"), "#e8e9ee")
        muted = qcolor(tokens.get("text_muted"), "#989aa3")
        accent = qcolor(tokens.get("accent"), aurora[1])

        # Extruded chat tile on the left, after a selection checkbox when active.
        tile_side = 42.0
        tile_left = body.left() + 14.0
        if selectable:
            box = QRectF(body.left() + 14.0, body.center().y() - 9.0, 18.0, 18.0)
            painter.setPen(QPen(with_alpha(accent if checked else muted, 0.85 if checked else 0.5), 1.4))
            if checked:
                painter.setBrush(with_alpha(accent, 0.92))
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box, 5.0, 5.0)
            if checked:
                pen = QPen(QColor(255, 255, 255), 2.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawLine(
                    QPointF(box.left() + 4.4, box.center().y() + 0.2),
                    QPointF(box.center().x() - 0.6, box.bottom() - 4.8),
                )
                painter.drawLine(
                    QPointF(box.center().x() - 0.6, box.bottom() - 4.8),
                    QPointF(box.right() - 4.0, box.top() + 4.8),
                )
            painter.setPen(Qt.PenStyle.NoPen)
            tile_left = box.right() + 12.0
        tile = QRectF(tile_left, body.center().y() - tile_side / 2.0, tile_side, tile_side)
        _paint_icon_tile(painter, tile, tokens, "chat", selected=selected or checked)

        flags = index.data(FLAGS_ROLE) or []
        title = str(index.data(TITLE_ROLE) or index.data(Qt.ItemDataRole.DisplayRole) or "")
        meta = str(index.data(META_ROLE) or "")
        if not meta and "\n" in title:
            title, meta = title.split("\n", 1)

        chips_width = float(len(flags)) * 66.0
        text_left = tile.right() + 16.0
        text_right = body.right() - 16.0 - chips_width
        width = max(40.0, text_right - text_left)

        title_font = QFont("Plus Jakarta Sans")
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        metrics = QFontMetrics(title_font)
        elided = metrics.elidedText(title or "Untitled session", Qt.TextElideMode.ElideRight, int(width))
        painter.setPen(text)
        painter.drawText(
            QRectF(text_left, body.top() + 15.0, width, 22.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided,
        )

        meta_font = QFont("Plus Jakarta Sans")
        meta_font.setPixelSize(11)
        painter.setFont(meta_font)
        muted_metrics = QFontMetrics(meta_font)
        elided_meta = muted_metrics.elidedText(meta, Qt.TextElideMode.ElideRight, int(width))
        painter.setPen(muted)
        painter.drawText(
            QRectF(text_left, body.top() + 38.0, width, 20.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided_meta,
        )

        # Right-hand chips: Pinned / Active.
        chip_x = body.right() - 16.0
        chip_font = QFont("Plus Jakarta Sans")
        chip_font.setPixelSize(10)
        chip_font.setWeight(QFont.Weight.DemiBold)
        chip_metrics = QFontMetrics(chip_font)
        for flag in reversed(list(flags)):
            chip_w = chip_metrics.horizontalAdvance(flag) + 20.0
            chip = QRectF(chip_x - chip_w, body.center().y() - 11.0, chip_w, 22.0)
            is_active = flag.lower() == "active"
            chip_color = accent if is_active else qcolor(aurora[2])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(with_alpha(chip_color, 0.18))
            painter.drawRoundedRect(chip, 11.0, 11.0)
            painter.setPen(QPen(with_alpha(chip_color, 0.55), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(chip.adjusted(0.5, 0.5, -0.5, -0.5), 10.5, 10.5)
            painter.setFont(chip_font)
            painter.setPen(chip_color.lighter(135) if not is_light_tokens(tokens) else chip_color.darker(120))
            painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), flag)
            chip_x -= chip_w + 6.0

        painter.restore()
