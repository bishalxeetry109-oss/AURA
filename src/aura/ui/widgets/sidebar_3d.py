"""Premium 3D sidebar components — sculpted glass rail tiles and depth slabs.

Sidebar chrome is hand-painted instead of composed from flat QSS fills so
every surface reads as a physical object: soft ambient shadow, a rounded glass
body with vertical light falloff, a specular top lip, a shaded bottom bevel
and an accent halo on the active item.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QBrush,
    QColor,
    QEasingCurve,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QPolygonF,
    QRadialGradient,
    QRectF,
    Qt,
    QToolButton,
    QVariantAnimation,
    QWidget,
)
from aura.ui.theme.tokens import active_tokens


def qcolor(value: Any, fallback: str = "#ffffff") -> QColor:
    """Coerce a theme token into a real QColor."""
    if isinstance(value, QColor):
        return QColor(value)
    color = QColor(str(value or fallback))
    if not color.isValid():
        color = QColor(fallback)
    return color


def with_alpha(color: QColor, alpha: float) -> QColor:
    out = QColor(color)
    out.setAlphaF(max(0.0, min(1.0, float(alpha))))
    return out


def mix(a: QColor, b: QColor, amount: float) -> QColor:
    amount = max(0.0, min(1.0, float(amount)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * amount),
        int(a.green() + (b.green() - a.green()) * amount),
        int(a.blue() + (b.blue() - a.blue()) * amount),
        int(a.alpha() + (b.alpha() - a.alpha()) * amount),
    )


def is_light_tokens(tokens: dict[str, Any]) -> bool:
    return qcolor(tokens.get("bg"), "#121316").lightness() > 128


def rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    clamped = max(0.0, min(radius, rect.width() / 2.0, rect.height() / 2.0))
    path.addRoundedRect(rect, clamped, clamped)
    return path


def paint_glass_slab(
    painter: QPainter,
    rect: QRectF | Any,
    tokens: dict[str, Any],
    *,
    radius: float = 12.0,
    lift: float = 0.0,
    active: bool = False,
    pressed: bool = False,
    sheen: float | None = None,
    accent: str = "",
    glow: float = 0.0,
) -> QRectF:
    """Paint a raised 3D glass slab and return the body rect it occupied."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    light = is_light_tokens(tokens)
    accent_c = qcolor(accent or tokens.get("accent"), "#6c94f5")
    surface = qcolor(tokens.get("surface"), "#191a1f")
    sidebar = qcolor(tokens.get("sidebar"), "#15161a")
    border = qcolor(tokens.get("border"), "#26272d")
    white = QColor(255, 255, 255)
    black = QColor(0, 0, 0)

    lift = max(0.0, min(1.0, float(lift)))
    body = QRectF(rect)
    if pressed:
        body = body.adjusted(2.0, 2.6, -2.0, -1.4)
    else:
        body = body.adjusted(2.0, 1.6, -2.0, -2.8)
    if body.width() <= 2.0 or body.height() <= 2.0:
        painter.restore()
        return body
    radius = max(1.0, min(radius, body.width() / 2.0, body.height() / 2.0))
    path = rounded_path(body, radius)

    # 1. Ambient drop shadow — stacked soft rectangles under the slab.
    if not pressed and body.width() > 8.0:
        layers = 5
        shadow_strength = 0.050 if not light else 0.045
        for i in range(layers, 0, -1):
            grow = i * (0.75 + lift * 0.9)
            shadow_rect = body.adjusted(
                -grow * 0.35,
                grow * 0.25,
                grow * 0.35,
                grow * 1.0 + 1.4 + lift * 1.8,
            )
            painter.fillPath(
                rounded_path(shadow_rect, radius + grow * 0.4),
                QColor(
                    0,
                    0,
                    0,
                    int(255 * shadow_strength * (1.0 - (i - 1) * 0.16) * (1.0 + lift * 0.6)),
                ),
            )

    # 2. Accent halo for active items and hovered tiles.
    if active or glow > 0.01 or lift > 0.01:
        strength = (0.34 if active else 0.0) + glow * 0.26 + (0.12 * lift if not active else 0.0)
        for i in range(5, 0, -1):
            halo_rect = body.adjusted(-i * 1.1, -i * 1.0, i * 1.1, i * 1.4)
            painter.fillPath(
                rounded_path(halo_rect, radius + i * 1.1),
                with_alpha(accent_c, strength * (0.42 / i)),
            )

    # 3. Glass body — top-lit vertical gradient with a lifted hover state.
    gradient = QLinearGradient(body.topLeft(), body.bottomLeft())
    if pressed:
        gradient.setColorAt(0.0, mix(sidebar, black, 0.30 if not light else 0.04))
        gradient.setColorAt(1.0, mix(surface, sidebar, 0.60))
    elif active:
        if light:
            gradient.setColorAt(0.0, mix(accent_c, white, 0.72))
            gradient.setColorAt(0.5, mix(accent_c, white, 0.83))
            gradient.setColorAt(1.0, mix(accent_c, white, 0.90))
        else:
            gradient.setColorAt(0.0, mix(accent_c, surface, 0.46))
            gradient.setColorAt(0.48, mix(accent_c, sidebar, 0.74))
            gradient.setColorAt(1.0, mix(surface, accent_c, 0.84))
    else:
        if light:
            gradient.setColorAt(0.0, mix(white, surface, 0.0))
            gradient.setColorAt(0.55, mix(white, surface, 0.35 - 0.08 * lift))
            gradient.setColorAt(1.0, mix(white, border, 0.48 - 0.12 * lift))
        else:
            gradient.setColorAt(0.0, mix(surface, white, 0.08 + 0.09 * lift))
            gradient.setColorAt(0.5, mix(surface, sidebar, 0.45 - 0.15 * lift))
            gradient.setColorAt(1.0, mix(sidebar, black, 0.28 - 0.05 * lift))
    painter.fillPath(path, QBrush(gradient))

    # 4. Gloss — a lighter upper lobe inside the glass.
    gloss_rect = QRectF(body.left() + 1.2, body.top() + 1.2, body.width() - 2.4, body.height() * 0.46)
    if gloss_rect.height() > 2.0:
        gloss_grad = QLinearGradient(gloss_rect.topLeft(), gloss_rect.bottomLeft())
        gloss_grad.setColorAt(0.0, QColor(255, 255, 255, 64 if not light else 120))
        gloss_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(rounded_path(gloss_rect, max(1.0, radius - 1.2)), QBrush(gloss_grad))

    # 5. Moving sheen sweep clipped to the body.
    if sheen is not None:
        painter.save()
        painter.setClipPath(path)
        pos = -0.35 + float(sheen) * 1.7
        x = body.left() + body.width() * pos
        band_w = max(8.0, body.width() * 0.18)
        skew = body.height() * 0.4
        band = QPainterPath()
        band.addPolygon(
            QPolygonF(
                [
                    QPointF(x, body.bottom()),
                    QPointF(x + band_w, body.bottom()),
                    QPointF(x + band_w + skew, body.top()),
                    QPointF(x + skew, body.top()),
                ]
            )
        )
        band_grad = QLinearGradient(QPointF(x, 0), QPointF(x + band_w + skew, 0))
        band_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        band_grad.setColorAt(0.5, QColor(255, 255, 255, 58 if not light else 84))
        band_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(band, QBrush(band_grad))
        painter.restore()

    # 6. Bevel border: accent rim when active, hairline otherwise.
    if active:
        border_pen = QPen(with_alpha(accent_c, 0.72 if not light else 0.58), 1.0)
    else:
        border_pen = QPen(
            with_alpha(border, (0.58 + 0.30 * lift) if not light else 0.95),
            1.0,
        )
    painter.setPen(border_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(rounded_path(body.adjusted(0.5, 0.5, -0.5, -0.5), max(1.0, radius - 0.5)))

    # 7. Specular top lip and shaded bottom bevel.
    lip_y = body.top() + 0.9
    lip_grad = QLinearGradient(QPointF(body.left(), lip_y), QPointF(body.right(), lip_y))
    lip_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
    lip_grad.setColorAt(0.5, QColor(255, 255, 255, 150 if not light else 215))
    lip_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setPen(QPen(QBrush(lip_grad), 1.0))
    pad = min(radius * 0.8, body.width() * 0.25)
    painter.drawLine(QPointF(body.left() + pad, lip_y), QPointF(body.right() - pad, lip_y))

    base_y = body.bottom() - 0.9
    shade_grad = QLinearGradient(QPointF(body.left(), base_y), QPointF(body.right(), base_y))
    shade_grad.setColorAt(0.0, QColor(0, 0, 0, 0))
    shade_grad.setColorAt(0.5, QColor(0, 0, 0, 78 if not light else 34))
    shade_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.setPen(QPen(QBrush(shade_grad), 1.0))
    painter.drawLine(QPointF(body.left() + pad, base_y), QPointF(body.right() - pad, base_y))

    painter.restore()
    return body


def paint_accent_bar(painter: QPainter, body: QRectF, accent: QColor, *, height_ratio: float = 0.5) -> None:
    """Paint the glowing active-item indicator bar inside a slab."""
    bar_h = max(12.0, body.height() * height_ratio)
    bar = QRectF(body.left() + 3.2, body.center().y() - bar_h / 2.0, 3.0, bar_h)
    for i in range(3, 0, -1):
        painter.fillPath(
            rounded_path(bar.adjusted(-i, -i, i, i), 3.0),
            with_alpha(accent, 0.15 / i),
        )
    painter.fillPath(rounded_path(bar, 1.6), accent)


class RailButton3D(QToolButton):
    """Activity-bar button painted as a bevelled 3D glass tile."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("railButton")
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = 0.0
        self._sheen: float | None = None
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(420)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)
        self.toggled.connect(lambda _checked=False: self.update())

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
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def _pulse_sheen(self) -> None:
        self._sheen = 0.0
        self._sheen_anim.stop()
        self._sheen_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(1.0)
        self._pulse_sheen()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Arrow keys move focus between activity-rail buttons."""
        key = event.key()
        if key in (
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
        ):
            parent = self.parentWidget()
            siblings = (
                [b for b in parent.findChildren(RailButton3D) if b.isVisibleTo(parent)]
                if parent is not None
                else []
            )
            siblings.sort(key=lambda b: b.mapTo(parent, b.rect().topLeft()).y())
            if self in siblings:
                index = siblings.index(self)
                if key == Qt.Key.Key_Up:
                    index = max(0, index - 1)
                elif key == Qt.Key.Key_Down:
                    index = min(len(siblings) - 1, index + 1)
                elif key == Qt.Key.Key_Home:
                    index = 0
                else:
                    index = len(siblings) - 1
                siblings[index].setFocus(Qt.FocusReason.TabFocusReason)
                event.accept()
                return
        super().keyPressEvent(event)

    def _icon_tint(self, tokens: dict[str, Any], checked: bool) -> str:
        if checked:
            return str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9")
        if self._hover > 0.35:
            return str(tokens.get("text") or "#e8e9ee")
        return str(tokens.get("text_muted") or "#989aa3")

    def _render_icon(self, tokens: dict[str, Any], checked: bool, size: int) -> QIcon:
        name = self.property("railIcon")
        if name:
            asset = f"nav_{name}"
            try:
                from aura.ui.widgets.icon_pack import has_icon, icon_icon

                if has_icon(asset):
                    tint = self._icon_tint(tokens, checked)
                    return icon_icon(asset, tint, size=size, glow=checked or self._hover > 0.35)
            except Exception:
                pass
        return self.icon()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        tokens = active_tokens()
        checked = self.isChecked()
        hover = max(0.0, min(1.0, self._hover))
        light = is_light_tokens(tokens)
        accent = qcolor(tokens.get("accent"), "#6c94f5")
        surface = qcolor(tokens.get("surface"), "#191a1f")
        border = qcolor(tokens.get("border"), "#26272d")
        white = QColor(255, 255, 255)
        black = QColor(0, 0, 0)

        body = QRectF(self.rect()).adjusted(2.0, 1.5, -2.0, -1.5)
        if self.isDown():
            body = body.adjusted(0.0, 0.8, 0.0, -0.4)
        radius = 9.0
        path = rounded_path(body, radius)

        if checked:
            for i in range(3, 0, -1):
                painter.fillPath(
                    rounded_path(body.adjusted(-i, -i * 0.8, i, i * 1.1), radius + i * 0.8),
                    with_alpha(accent, 0.10 / i),
                )
        else:
            shadow_alpha = (0.07 + 0.05 * hover) if not light else 0.05
            for i in (2, 1):
                painter.fillPath(
                    rounded_path(body.adjusted(-i * 0.5, i * 0.6, i * 0.5, i * 0.9), radius + i * 0.4),
                    QColor(0, 0, 0, int(255 * shadow_alpha / i)),
                )

        gradient = QLinearGradient(body.topLeft(), body.bottomLeft())
        if self.isDown():
            gradient.setColorAt(0.0, mix(surface, black, 0.28 if not light else 0.05))
            gradient.setColorAt(1.0, mix(surface, accent if checked else surface, 0.10))
        elif checked:
            if light:
                gradient.setColorAt(0.0, mix(accent, white, 0.72))
                gradient.setColorAt(1.0, mix(accent, white, 0.84))
            else:
                gradient.setColorAt(0.0, mix(accent, surface, 0.58))
                gradient.setColorAt(1.0, mix(accent, surface, 0.82))
        else:
            if light:
                base = 0.62 + 0.34 * hover
                gradient.setColorAt(0.0, QColor(255, 255, 255, int(255 * base)))
                gradient.setColorAt(1.0, mix(white, surface, 0.12 + 0.05 * hover))
            else:
                alpha = int(38 + 46 * hover)
                gradient.setColorAt(0.0, with_alpha(mix(surface, white, 0.16 + 0.22 * hover), alpha / 255.0))
                gradient.setColorAt(1.0, with_alpha(mix(surface, black, 0.18 - 0.08 * hover), alpha / 255.0))
        painter.fillPath(path, QBrush(gradient))

        if not self.isDown() and (self._sheen is not None or hover > 0.01):
            painter.save()
            painter.setClipPath(path)
            lip_h = max(6.0, body.height() * 0.42)
            lip = QRectF(body.left() + 1.0, body.top() + 1.0, body.width() - 2.0, lip_h)
            lip_grad = QLinearGradient(lip.topLeft(), lip.bottomLeft())
            lip_grad.setColorAt(0.0, QColor(255, 255, 255, int((46 if not light else 96) + 30 * hover)))
            lip_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillPath(rounded_path(lip, max(1.0, radius - 1.0)), QBrush(lip_grad))
            if self._sheen is not None and not checked:
                x = body.left() - body.width() + (self._sheen * body.width() * 2.0)
                band = QLinearGradient(QPointF(x, 0.0), QPointF(x + body.width() * 0.55, 0.0))
                band.setColorAt(0.0, QColor(255, 255, 255, 0))
                band.setColorAt(0.5, QColor(255, 255, 255, 34 if not light else 60))
                band.setColorAt(1.0, QColor(255, 255, 255, 0))
                band_path = QPainterPath()
                band_path.addPolygon(
                    QPolygonF(
                        [
                            QPointF(x, body.bottom()),
                            QPointF(x + body.width() * 0.28, body.bottom()),
                            QPointF(x + body.width() * 0.55 + body.height() * 0.3, body.top()),
                            QPointF(x + body.width() * 0.3, body.top()),
                        ]
                    )
                )
                painter.fillPath(band_path, QBrush(band))
            painter.restore()

        if checked:
            painter.setPen(QPen(with_alpha(accent, 0.62 if not light else 0.48), 1.0))
        elif hover > 0.01:
            painter.setPen(QPen(with_alpha(border, (0.30 + 0.40 * hover) if not light else 0.55), 1.0))
        else:
            painter.setPen(QPen(with_alpha(border, 0.16 if not light else 0.22), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(rounded_path(body.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5))

        if checked:
            paint_accent_bar(painter, body, accent, height_ratio=0.42)

        if checked or hover > 0.02:
            halo = QRadialGradient(body.center(), body.width() * 0.6)
            halo.setColorAt(0.0, with_alpha(accent, (0.22 if checked else 0.0) + 0.12 * hover * (0 if checked else 1)))
            halo.setColorAt(1.0, with_alpha(accent, 0.0))
            painter.fillPath(path, QBrush(halo))

        icon_size = self.iconSize()
        size = max(13, icon_size.width() if icon_size.width() > 0 else 15)
        icon = self._render_icon(tokens, checked, size)
        if not icon.isNull():
            shift = 0.5 * hover
            target = QRectF(
                body.center().x() - size / 2.0,
                body.center().y() - size / 2.0 - shift,
                size,
                size,
            )
            painter.save()
            painter.setOpacity(0.28)
            icon.paint(painter, target.translated(0.0, 1.0).toRect(), Qt.AlignmentFlag.AlignCenter)
            painter.restore()
            icon.paint(painter, target.toRect(), Qt.AlignmentFlag.AlignCenter)
        else:
            glyph = self.text()
            if glyph:
                painter.setPen(qcolor(tokens.get("text") if checked else tokens.get("text_muted")))
                font = self.font()
                font.setPointSizeF(max(9.0, font.pointSizeF()))
                painter.setFont(font)
                painter.drawText(body, Qt.AlignmentFlag.AlignCenter, glyph)

        if self.hasFocus():
            painter.setPen(QPen(with_alpha(accent, 0.85), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(rounded_path(body.adjusted(1.0, 1.0, -1.0, -1.0), max(1.0, radius - 1.0)))
