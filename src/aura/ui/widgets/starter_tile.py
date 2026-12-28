"""Quick-start cards for the agent empty state.

Each tile is a QPushButton so keyboard focus, Enter/Space activation and
existing click wiring keep working, but it paints its own material: a glass
slab with a layered ground shadow, a tinted accent glyph, a title and a short
description, hover lift, cursor-following glare and a single light sweep.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QBrush,
    QColor,
    QEasingCurve,
    QFont,
    QFontMetrics,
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
    Qt,
    QTransform,
    QVariantAnimation,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.file_icons import ui_icon


def _with_alpha(color: QColor, alpha: float) -> QColor:
    out = QColor(color)
    out.setAlphaF(max(0.0, min(1.0, float(alpha))))
    return out


def _is_light(tokens: dict[str, Any]) -> bool:
    return QColor(str(tokens.get("bg") or "#121316")).lightness() > 128


class StarterTile(QPushButton):
    """Raised, cursor-reactive quick-start tile."""

    def __init__(
        self,
        text: str,
        icon_name: str = "file",
        tokens: dict[str, Any] | None = None,
        parent=None,
        *,
        description: str = "",
    ) -> None:
        super().__init__(text, parent)
        self.setObjectName("starterCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self.setFlat(True)
        self.setAutoDefault(False)
        self.setMinimumWidth(156)
        self.setFixedHeight(68)
        self.setAccessibleName(text)
        self.setToolTip(f"{text} — {description}" if description else text)
        self._icon_name = icon_name
        self._description = description
        self._tokens = dict(tokens or active_tokens())
        self._animated = True
        self._hover = 0.0
        self._sheen: float | None = None
        self._glare = (0.0, 0.0)
        self._tilt = (0.0, 0.0)

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(180)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(460)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)
        self.pressed.connect(self.update)
        self.released.connect(self.update)

    def description(self) -> str:
        return self._description

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or active_tokens())
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if not self._animated:
            self._hover_anim.stop()
            self._sheen_anim.stop()
            self._hover = 0.0
            self._sheen = None
            self._glare = (0.0, 0.0)
            self._tilt = (0.0, 0.0)
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(256, 68)

    def _on_hover_value(self, value: Any) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value: Any) -> None:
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

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(1.0)
        if self._animated:
            self._sheen = 0.0
            self._sheen_anim.stop()
            self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(0.0)
        self._glare = (0.0, 0.0)
        self._tilt = (0.0, 0.0)
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self.width() > 0 and self.height() > 0:
            pos = event.position()
            nx = max(-1.0, min(1.0, (pos.x() / self.width() - 0.5) * 2.0))
            ny = max(-1.0, min(1.0, (pos.y() / self.height() - 0.5) * 2.0))
            self._glare = (nx, ny)
            self._tilt = (nx, ny) if self._animated else (0.0, 0.0)
            self.update()
        super().mouseMoveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = self._tokens
        light = _is_light(tokens)
        shadow_scale = max(
            0.55, float(tokens.get("shadow_weight") or (0.10 if light else 0.40)) / 0.40
        )
        specular_scale = max(0.45, float(tokens.get("specular_weight") or 0.88) / 0.88)
        accent = QColor(str(tokens.get("accent") or "#6c94f5"))
        accent_soft = QColor(str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9"))
        text_color = QColor(str(tokens.get("text") or "#e8e9ee"))
        muted = QColor(str(tokens.get("text_muted") or "#989aa3"))
        surface = QColor(str(tokens.get("surface") or "#191a1f"))
        hover = self._hover
        pressed = self.isDown()
        lift = hover * 1.8 + (0.9 if pressed else 0.0)
        gx, gy = self._glare

        painter.save()
        tilt_x, tilt_y = self._tilt
        if self._animated and hover > 0.01 and (abs(tilt_x) > 0.001 or abs(tilt_y) > 0.001):
            cx = self.width() * 0.5
            cy = self.height() * 0.5
            tilt = QTransform(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, -tilt_x * 0.00042, -tilt_y * 0.00042, 1.0)
            tilt.translate(cx, cy)
            tilt.translate(-cx, -cy)
            painter.setTransform(tilt, True)
        painter.translate(0.0, -lift if not pressed else 0.0)
        body = QRectF(1.0, 1.5, float(self.width()) - 2.0, float(self.height()) - 6.0)
        radius = 13.0

        # Ground shadow — weighted so the material packs read differently.
        shadow_color = QColor(15, 23, 42) if light else QColor(0, 0, 0)
        for step, spread in enumerate((4.0, 2.4, 1.1)):
            alpha = (
                (0.09 if light else 0.20)
                * shadow_scale
                * (1.0 - step * 0.24)
                * (0.60 + 0.55 * hover)
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_with_alpha(shadow_color, alpha))
            painter.drawRoundedRect(body.translated(0.0, spread + lift * 0.4), radius, radius)

        body_path = QPainterPath()
        body_path.addRoundedRect(body, radius, radius)

        # Glass fill over the ambient canvas.
        if light:
            top = QColor(255, 255, 255, 246)
            bottom = QColor(238, 242, 250, 232)
        else:
            top = QColor(surface.lighter(124))
            top.setAlpha(214)
            bottom = QColor(surface.darker(116))
            bottom.setAlpha(188)
        fill = QLinearGradient(body.topLeft(), body.bottomLeft())
        fill.setColorAt(0.0, top)
        fill.setColorAt(0.55, top if light else QColor(top.red(), top.green(), top.blue(), top.alpha() - 14))
        fill.setColorAt(1.0, bottom)
        painter.setBrush(QBrush(fill))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(body_path)

        # Cursor-following light spot + accent breath on hover.
        spot = QRadialGradient(
            QPointF(body.center().x() + gx * body.width() * 0.38, body.center().y() + gy * body.height() * 0.40),
            body.width() * 0.62,
        )
        spot.setColorAt(0.0, _with_alpha(QColor("#ffffff"), (0.10 if light else 0.14) * hover))
        spot.setColorAt(0.55, _with_alpha(accent_soft, 0.07 * hover))
        spot.setColorAt(1.0, _with_alpha(accent_soft, 0.0))
        painter.setBrush(QBrush(spot))
        painter.setClipPath(body_path)
        painter.drawRect(body)
        painter.setClipping(False)

        # Single slanted light sweep on hover.
        if self._sheen is not None:
            x = body.left() - body.width() * 0.42 + self._sheen * body.width() * 1.92
            band = QPolygonF(
                [
                    QPointF(x, body.top()),
                    QPointF(x + body.width() * 0.22, body.top()),
                    QPointF(x + body.width() * 0.06, body.bottom()),
                    QPointF(x - body.width() * 0.16, body.bottom()),
                ]
            )
            painter.save()
            painter.setClipPath(body_path)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 36 if not light else 104))
            painter.drawPolygon(band)
            painter.restore()

        # Hairline border; accent on hover.
        rest_border = _with_alpha(QColor("#17181c"), 0.09) if light else _with_alpha(QColor("#ffffff"), 0.08)
        hover_border = _with_alpha(accent, 0.58)
        painter.setPen(QPen(_mix(rest_border, hover_border, hover), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(body_path)
        crown_alpha = min(255, int((88 if not light else 236) * specular_scale))
        painter.setPen(QPen(QColor(255, 255, 255, crown_alpha), 1.0))
        painter.drawLine(
            QPointF(body.left() + radius, body.top() + 1.0),
            QPointF(body.right() - radius, body.top() + 1.0),
        )

        # Tinted accent glyph tile (quiet, no heavy gradient slab).
        icon_size = 30.0
        icon_rect = QRectF(body.left() + 12.0, body.center().y() - icon_size / 2.0, icon_size, icon_size)
        tint_alpha = (0.11 if light else 0.15) + 0.10 * hover
        painter.setPen(QPen(_with_alpha(accent, 0.26 + 0.30 * hover), 1.0))
        painter.setBrush(_with_alpha(accent, tint_alpha))
        painter.drawRoundedRect(icon_rect.adjusted(0.5, 0.5, -0.5, -0.5), 9.0, 9.0)
        icon = ui_icon(self._icon_name, accent_soft.name() if not light else accent.name(), size=15)
        if not icon.isNull():
            icon.paint(
                painter,
                icon_rect.adjusted(7.0, 7.0, -7.0, -7.0).toRect(),
                Qt.AlignmentFlag.AlignCenter,
            )

        # Title + description hierarchy.
        title_font = QFont(self.font())
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        text_left = icon_rect.right() + 11.0
        text_right = body.right() - 26.0
        available = max(24.0, text_right - text_left)
        metrics = QFontMetrics(title_font)
        elided = metrics.elidedText(self.text(), Qt.TextElideMode.ElideRight, int(available))
        painter.setPen(text_color)
        if self._description:
            title_rect = QRectF(text_left, body.top() + 11.0, available, 20.0)
            painter.drawText(
                title_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                elided,
            )
            desc_font = QFont(self.font())
            desc_font.setPixelSize(11)
            desc_font.setWeight(QFont.Weight.Normal)
            painter.setFont(desc_font)
            painter.setPen(_with_alpha(muted, 0.92))
            desc_metrics = QFontMetrics(desc_font)
            desc_elided = desc_metrics.elidedText(
                self._description, Qt.TextElideMode.ElideRight, int(available)
            )
            desc_rect = QRectF(text_left, body.top() + 29.0, available, 18.0)
            painter.drawText(
                desc_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                desc_elided,
            )
        else:
            painter.drawText(
                QRectF(text_left, body.top(), available, body.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                elided,
            )

        # Quiet action arrow.
        arrow_alpha = 0.26 + 0.62 * hover
        arrow_color = _with_alpha(accent_soft if not light else accent, arrow_alpha)
        painter.setPen(QPen(arrow_color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        ax = body.right() - 16.0 + 2.0 * hover
        ay = body.center().y()
        painter.drawLine(QPointF(ax - 4.0, ay), QPointF(ax + 2.0, ay))
        painter.drawLine(QPointF(ax - 0.2, ay - 2.4), QPointF(ax + 2.0, ay))
        painter.drawLine(QPointF(ax - 0.2, ay + 2.4), QPointF(ax + 2.0, ay))
        painter.restore()

        if self.hasFocus():
            painter.setPen(QPen(_with_alpha(accent, 0.85), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -5.0), 11.0, 11.0)
        painter.end()


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )
