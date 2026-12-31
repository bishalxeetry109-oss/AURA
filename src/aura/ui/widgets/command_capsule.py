"""Extruded glass command capsule for the title strip.

The command center is the most-seen control in the shell, so it is painted as
a physical object rather than a flat pill: layered ground shadow, a lit top
lip, a shaded underside, a slow travelling specular sweep, a pointer-tracked
glow on hover and a press sink. Reduced motion freezes the sweep at its rest
frame and drops the hover easing.
"""
from __future__ import annotations

import math
import time

from aura.ui.motion import decorative_update
from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QRadialGradient,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QToolButton,
    QVariantAnimation,
)
from aura.ui.theme.materials import foreground_for, motion_material_for
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.sidebar_3d import is_light_tokens, qcolor, with_alpha


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


class CommandCapsule(QToolButton):
    """Float-glass capsule with a live specular sweep and pointer glow."""

    def __init__(self, parent=None, tokens: dict | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("commandCenter")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self._tokens = dict(tokens or {})
        self._material = motion_material_for("dark")
        self._theme = "dark"
        self._animated = True
        self._phase = 0.0
        self._hover = 0.0
        self._busy = False
        self._glow_x = 0.5
        self._started = time.monotonic()
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover)
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    # -- public API -----------------------------------------------------
    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_theme(self, theme: str | None) -> None:
        """Adopt a theme's motion pack (sweep rhythm and specular strength)."""
        self._material = motion_material_for(theme)
        self._theme = str(theme or "dark")
        self.update()

    def shimmer_strength(self) -> float:
        """Hover-sheen multiplier from the theme's foreground glint cadence."""
        rate = float(foreground_for(self._theme).get("glint_rate", 1.0))
        return max(0.45, min(1.5, 0.75 + 0.25 * rate))

    def material(self) -> dict[str, float]:
        return dict(self._material)

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if self._animated and self.isVisible():
            self._started = time.monotonic()
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def is_animating(self) -> bool:
        return bool(self._timer.isActive())

    def set_phase(self, value: float) -> None:
        self._phase = float(value)
        self.update()

    def set_hovered(self, value: bool) -> None:
        """Snap the hover lift (used by tests and keyboard focus mirroring)."""
        self._hover = 1.0 if value else 0.0
        self.update()

    def set_busy(self, busy: bool) -> None:
        """Mirror the agent state: a busy capsule pulses its accent light."""
        self._busy = bool(busy)
        self.update()

    def is_busy(self) -> bool:
        return bool(self._busy)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(360, 24)

    # -- animation ------------------------------------------------------
    def _on_hover(self, value) -> None:
        self._hover = max(0.0, min(1.0, float(value)))
        self.update()

    def _tick(self) -> None:
        self._phase = time.monotonic() - self._started
        if decorative_update(self):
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
        self._glow_x = 0.5
        if self._animated:
            self._hover_anim.stop()
            self._hover_anim.setStartValue(self._hover)
            self._hover_anim.setEndValue(0.0)
            self._hover_anim.start()
        else:
            self._hover = 0.0
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        width = max(1.0, float(self.width()))
        self._glow_x = max(0.0, min(1.0, float(event.position().x()) / width))
        self.update()
        super().mouseMoveEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._started = time.monotonic()
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    # -- painting -------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = self._tokens or active_tokens()
        light = is_light_tokens(tokens)
        accent = qcolor(tokens.get("accent"), "#8b7bff")
        accent_soft = qcolor(tokens.get("accent_soft"), accent)
        text_color = qcolor(tokens.get("text"), "#ececff")
        muted = qcolor(tokens.get("text_muted"), "#9a9cc9")
        surface = qcolor(tokens.get("surface"), "#12122e")
        surface_alt = qcolor(tokens.get("surface_alt"), "#1a1a44")
        border = qcolor(tokens.get("border_strong"), "#35357a")
        spec = float(tokens.get("specular_weight", 1.0))
        material = self._material
        hover = max(0.0, min(1.0, self._hover))
        busy = self._busy and self._animated
        pulse = 0.5 + 0.5 * math.sin(self._phase * 2.4) if busy else 0.0
        pressed = self.isDown()
        lift = -1.0 if pressed else 1.4 * hover
        width, height = float(self.width()), float(self.height())
        if width <= 0 or height <= 0:
            painter.end()
            return
        body = QRectF(1.0, 1.0 - lift, width - 2.0, height - 4.0)
        radius = body.height() / 2.0
        body_path = QPainterPath()
        body_path.addRoundedRect(body, radius, radius)

        # 1) Ground shadow: two soft layers that deepen as the capsule lifts.
        shadow_alpha = (0.30 if light else 0.52) * (0.8 + 0.5 * hover)
        if pressed:
            shadow_alpha *= 0.7
        painter.setPen(Qt.PenStyle.NoPen)
        for index, spread in enumerate((0.0, 1.6)):
            layer = QPainterPath()
            layer.addRoundedRect(
                body.adjusted(0.0, 1.0 + spread, 0.0, 1.2 + spread * 1.4),
                radius,
                radius,
            )
            painter.setBrush(QColor(0, 0, 0, int(255 * shadow_alpha / (1.6 + index))))
            painter.drawPath(layer)

        # 2) Halo: accent light escaping around the rim (hover or agent work).
        halo_strength = 0.16 * hover + (0.10 + 0.24 * pulse if busy else 0.0)
        if halo_strength > 0.01:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(with_alpha(accent, min(0.55, halo_strength)), 3.4))
            painter.drawPath(body_path)

        # 3) Glass body: lit upper face fading into a shaded base.
        top_color = _mix(surface_alt, QColor("#ffffff"), 0.50 if light else 0.13)
        bottom_color = _mix(surface, QColor("#000000"), 0.02 if light else 0.28)
        fill = QLinearGradient(body.topLeft(), body.bottomLeft())
        fill.setColorAt(0.0, with_alpha(top_color, 0.97))
        fill.setColorAt(0.52, with_alpha(surface_alt, 0.93))
        fill.setColorAt(1.0, with_alpha(bottom_color, 0.96))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(body_path)

        painter.save()
        painter.setClipPath(body_path)

        # 4) Underside shade grounds the capsule.
        shade = QLinearGradient(body.topLeft(), body.bottomLeft())
        shade.setColorAt(0.55, QColor(0, 0, 0, 0))
        shade.setColorAt(1.0, QColor(0, 0, 0, 20 if light else 74))
        painter.fillRect(body, shade)

        # 5) Specular lip along the lit top edge.
        lip = QLinearGradient(body.topLeft(), body.topRight())
        lip_alpha = 0.30 * max(0.4, spec)
        lip.setColorAt(0.0, QColor(255, 255, 255, 0))
        lip.setColorAt(0.16, QColor(255, 255, 255, int(255 * lip_alpha)))
        lip.setColorAt(0.84, QColor(255, 255, 255, int(255 * lip_alpha)))
        lip.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(lip, 1.0))
        painter.drawLine(
            QPointF(body.left() + radius * 0.7, body.top() + 0.8),
            QPointF(body.right() - radius * 0.7, body.top() + 0.8),
        )

        # 6) Travelling specular sweep, clipped inside the glass.
        period = max(4.0, float(material.get("sweep_period", 11.0)))
        if busy:
            period *= 0.5
        cycle = (self._phase / period) % 1.0
        band_width = max(72.0, body.width() * 0.28)
        band_x = body.left() - band_width + cycle * (body.width() + band_width * 2.0)
        slant = body.height() * 0.45
        band_path = QPainterPath()
        band_path.moveTo(band_x - band_width / 2.0, body.top())
        band_path.lineTo(band_x + band_width / 2.0, body.top())
        band_path.lineTo(band_x + band_width / 2.0 - slant, body.bottom())
        band_path.lineTo(band_x - band_width / 2.0 - slant, body.bottom())
        band_path.closeSubpath()
        glint = QLinearGradient(band_x - band_width / 2.0, 0.0, band_x + band_width / 2.0, 0.0)
        peak = int(max(0.0, min(1.0, 0.20 * float(material.get("specular", 1.0)))) * 255)
        glint.setColorAt(0.0, QColor(255, 255, 255, 0))
        glint.setColorAt(0.5, QColor(255, 255, 255, peak))
        glint.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glint)
        painter.drawPath(band_path)

        # 7) Pointer-tracked glow: light pooled under the cursor.
        if hover > 0.01:
            glow_center = QPointF(body.left() + self._glow_x * body.width(), body.center().y())
            glow_radius = max(60.0, body.width() * 0.34)
            glow = QRadialGradient(glow_center, glow_radius)
            glow.setColorAt(0.0, with_alpha(accent_soft, 0.30 * hover))
            glow.setColorAt(0.6, with_alpha(accent, 0.10 * hover))
            glow.setColorAt(1.0, with_alpha(accent, 0.0))
            painter.setBrush(glow)
            painter.drawRect(body)

        # 7b) Hover shimmer: the shared shaft sprite bloom along the capsule.
        if hover > 0.01:
            try:
                from aura.ui.widgets.foreground_atmosphere import shaft_sprite

                sprite = shaft_sprite(accent_soft.name())
                bloom_len = max(body.width() * 0.9, 120.0)
                bloom_thick = max(body.height() * 1.8, 36.0)
                painter.save()
                painter.translate(
                    QPointF(body.left() + self._glow_x * body.width(), body.center().y())
                )
                painter.scale(1.0, max(0.02, bloom_thick / bloom_len))
                painter.setOpacity(min(1.0, 0.32 * hover * self.shimmer_strength()))
                half = bloom_len / 2.0
                painter.drawPixmap(
                    QRectF(-half, -half, bloom_len, bloom_len),
                    sprite,
                    QRectF(sprite.rect()),
                )
                painter.restore()
            except Exception:
                pass

        painter.restore()

        # 8) Rim: bright at the top, accent through the sides, shaded base.
        rim = QLinearGradient(body.topLeft(), body.bottomLeft())
        rim.setColorAt(0.0, QColor(255, 255, 255, int(255 * min(0.6, 0.30 * spec + 0.16 * hover))))
        rim.setColorAt(0.55, with_alpha(accent, min(1.0, 0.30 + 0.34 * hover + 0.28 * pulse)))
        rim.setColorAt(1.0, with_alpha(border, 0.55))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(rim, 1.0))
        painter.drawPath(body_path)

        if self.hasFocus():
            painter.setPen(QPen(with_alpha(accent_soft, 0.9), 1.4))
            painter.drawRoundedRect(body.adjusted(-0.8, -0.8, 0.8, 0.8), radius + 0.8, radius + 0.8)

        # 9) Vector magnifier: reads crisper than the text glyph at 12 px.
        icon_x = body.left() + 15.0
        center_y = body.center().y()
        icon_color = _mix(muted, accent_soft, 0.45 + 0.45 * hover)
        icon_pen = QPen(icon_color, 1.55)
        icon_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(icon_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(icon_x - 0.9, center_y - 0.9), 3.2, 3.2)
        painter.drawLine(QPointF(icon_x + 1.5, center_y + 1.5), QPointF(icon_x + 4.2, center_y + 4.2))

        # 10) Label: muted at rest, bright under the pointer.
        label = self.text().replace("\u2315", "").strip()
        if label:
            font = QFont(self.font())
            font.setPointSizeF(8.5)
            text_left = body.left() + 27.0
            text_right = body.right() - 50.0
            available = max(20.0, text_right - text_left)
            metrics = QFontMetricsF(font)
            elided = metrics.elidedText(label, Qt.TextElideMode.ElideRight, available)
            painter.setFont(font)
            painter.setPen(_mix(muted, text_color, 0.2 + 0.8 * hover))
            painter.drawText(
                QRectF(text_left, body.top(), available, body.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                elided,
            )
        painter.end()
