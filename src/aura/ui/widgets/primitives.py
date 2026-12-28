"""Small shared UI primitives for the KALI shell.

These wrap existing Qt widgets so workspaces share one look and one API instead
of repeating labels, badges and empty-state markup.
"""
from __future__ import annotations

import math

from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QPushButton,
    QRectF,
    Qt,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
)

SHEEN_DURATION_MS = 260
SHEEN_EASING = QEasingCurve.Type.OutCubic
_SHEEN_DEPTH_SCALE = 1.0
_SHEEN_BUSY = False


def set_sheen_depth_scale(scale: float) -> None:
    """Depth Level multiplier: cinematic sweeps a little faster, subtle slower."""
    global _SHEEN_DEPTH_SCALE
    _SHEEN_DEPTH_SCALE = max(0.2, min(2.0, float(scale)))


def set_sheen_busy(on: bool) -> None:
    """While the agent is generating, hover sweeps run a little faster."""
    global _SHEEN_BUSY
    _SHEEN_BUSY = bool(on)


def sheen_duration_for(glint_rate: float = 1.0) -> int:
    """Duration for one hover sweep at the current Depth Level and theme tempo."""
    rate = max(0.4, min(1.9, float(glint_rate)))
    base = SHEEN_DURATION_MS / (0.6 + 0.4 * rate)
    paced = base / (0.55 + 0.45 * _SHEEN_DEPTH_SCALE)
    if _SHEEN_BUSY:
        paced *= 0.7
    return max(90, int(paced))


def sheen_animation(parent: QWidget | None = None, glint_rate: float = 1.0) -> QVariantAnimation:
    """The shared hover-sheen cadence for headers, chips and panel tabs."""
    anim = QVariantAnimation(parent)
    anim.setDuration(sheen_duration_for(glint_rate))
    anim.setEasingCurve(SHEEN_EASING)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    return anim


def paint_panel_tab(
    painter: QPainter,
    rect: QRectF,
    hover: float = 0.0,
    tokens: dict | None = None,
) -> bool:
    """Paint one panel header as a raised glass tab.

    The tab reads as a small physical object: a lit top hairline, a shaded
    base, an accent light pillar on the left and a hover wash that trails
    away from the pillar. ``hover`` is a 0..1 level so the caller can ease it.
    """
    width = float(rect.width())
    height = float(rect.height())
    if width < 4.0 or height < 4.0:
        return False
    tokens = tokens or {}
    bg = QColor(str(tokens.get("bg") or "#121316"))
    light = bg.isValid() and bg.lightness() > 128
    accent = QColor(str(tokens.get("accent") or "#6c94f5"))
    if not accent.isValid():
        accent = QColor("#6c94f5")
    level = max(0.0, min(1.0, float(hover)))
    specular_scale = max(0.45, float(tokens.get("specular_weight") or 0.88) / 0.88)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    slab = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    radius = min(7.0, slab.height() / 2.0)
    path = QPainterPath()
    path.addRoundedRect(slab, radius, radius)

    if light:
        top = QColor(15, 23, 42, int(10 + 14 * level))
        bottom = QColor(255, 255, 255, int(170 + 40 * level))
        stroke = QColor(15, 23, 42, int(20 + 16 * level))
        specular = QColor(255, 255, 255, min(255, int(210 * specular_scale)))
    else:
        top = QColor(255, 255, 255, int(14 + 14 * level))
        bottom = QColor(255, 255, 255, int(3 + 6 * level))
        stroke = QColor(255, 255, 255, int(18 + 16 * level))
        specular = QColor(255, 255, 255, min(255, int(42 * specular_scale)))

    fill = QLinearGradient(slab.topLeft(), slab.bottomLeft())
    fill.setColorAt(0.0, top)
    fill.setColorAt(1.0, bottom)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    painter.drawPath(path)

    if level > 0.01:
        wash = QLinearGradient(slab.left(), 0.0, slab.left() + slab.width() * 0.55, 0.0)
        near = QColor(accent)
        near.setAlphaF(min(1.0, 0.12 * level * specular_scale))
        far = QColor(accent)
        far.setAlphaF(0.0)
        wash.setColorAt(0.0, near)
        wash.setColorAt(1.0, far)
        painter.save()
        painter.setClipPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(wash)
        painter.drawRect(slab)
        painter.restore()

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(stroke, 1.0))
    painter.drawPath(path)

    painter.setPen(QPen(specular, 1.0))
    painter.drawLine(
        QPointF(slab.left() + radius, slab.top() + 0.5),
        QPointF(slab.right() - radius, slab.top() + 0.5),
    )

    pillar_height = max(8.0, slab.height() * 0.52)
    pillar = QRectF(
        slab.left() + 5.0, slab.center().y() - pillar_height / 2.0, 3.0, pillar_height
    )
    pillar_fill = QLinearGradient(pillar.topLeft(), pillar.bottomLeft())
    head = QColor(accent)
    head.setAlphaF(0.60 + 0.32 * level)
    tail = QColor(accent)
    tail.setAlphaF(0.32 + 0.30 * level)
    pillar_fill.setColorAt(0.0, head)
    pillar_fill.setColorAt(1.0, tail)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(pillar_fill)
    painter.drawRoundedRect(pillar, 1.5, 1.5)
    if level > 0.01:
        try:
            from aura.ui.widgets.foreground_atmosphere import shaft_sprite

            sprite = shaft_sprite(accent.name())
            bloom_len = max(slab.width() * 0.90, 44.0)
            bloom_thick = max(slab.height() * 1.5, 22.0)
            painter.save()
            painter.translate(QPointF(slab.left() + 9.0, slab.center().y()))
            painter.scale(1.0, max(0.02, bloom_thick / bloom_len))
            painter.setOpacity(min(1.0, 0.34 * level))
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
    return True


class SectionHeader(QWidget):
    """Small uppercase panel title painted as a raised glass tab."""

    def __init__(
        self,
        title: str,
        action_text: str = "",
        action=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 5, 8, 6)
        layout.setSpacing(6)
        self.label = QLabel(title.upper())
        self.label.setObjectName("panelTitle")
        layout.addWidget(self.label)
        layout.addStretch(1)
        self.action_button: QPushButton | None = None
        if action_text and action is not None:
            self.action_button = QPushButton(action_text)
            self.action_button.setObjectName("compactButton")
            self.action_button.setProperty("secondary", True)
            self.action_button.clicked.connect(action)
            layout.addWidget(self.action_button)
        self._hover = 0.0
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(160)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen = 0.0
        self._sheen_gain = 1.0
        self._sheen_anim = sheen_animation(self)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def sheen_level(self) -> float:
        return float(self._sheen)

    def sheen_gain(self) -> float:
        return float(self._sheen_gain)

    def sheen_gain_for_panel(self) -> float:
        """Full gain while this header's dock holds focus, quieter otherwise."""
        from aura.ui.qt import QApplication, QDockWidget

        focused = QApplication.focusWidget()
        if focused is None:
            return 1.0
        node = self.parentWidget()
        while node is not None and not isinstance(node, QDockWidget):
            node = node.parentWidget()
        if node is None:
            return 1.0
        return 1.0 if (focused is node or node.isAncestorOf(focused)) else 0.35

    def set_title(self, text: str) -> None:
        self.label.setText(text.upper())

    def hover_level(self) -> float:
        return self._hover

    def set_hover_level(self, value: float) -> None:
        self._hover_anim.stop()
        self._hover = max(0.0, min(1.0, float(value)))
        self.update()

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _animate_hover(self, target: float) -> None:
        from aura.ui.motion import easing, motion_allowed

        if not motion_allowed():
            self.set_hover_level(target)
            return
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.setEasingCurve(easing("enter"))
        self._hover_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        from aura.ui.motion import motion_allowed

        self._animate_hover(1.0)
        self._sheen_gain = self.sheen_gain_for_panel()
        if motion_allowed():
            self._sheen_anim.stop()
            self._sheen_anim.setDuration(sheen_duration_for())
            self._sheen = 0.0
            self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._sheen_anim.stop()
        self._sheen = 0.0
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        from aura.ui.theme.tokens import active_tokens

        painter = QPainter(self)
        paint_panel_tab(painter, QRectF(self.rect()), self._hover, active_tokens())
        t = self._sheen
        if 0.0 < t < 0.999:
            fade = math.sin(math.pi * t)
            if fade > 0.01:
                body = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
                radius = min(7.0, body.height() / 2.0)
                path = QPainterPath()
                path.addRoundedRect(body, radius, radius)
                painter.setClipPath(path)
                band = max(16.0, body.width() * 0.26)
                x = body.left() - band + (body.width() + band * 2.0) * t
                grad = QLinearGradient(x - band, body.top(), x + band, body.bottom())
                grad.setColorAt(0.0, QColor(255, 255, 255, 0))
                grad.setColorAt(0.5, QColor(255, 255, 255, int(52 * fade * self._sheen_gain)))
                grad.setColorAt(1.0, QColor(255, 255, 255, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(grad)
                painter.drawRect(body)
        painter.end()


class StatusBadge(QLabel):
    """Rounded status chip. States: idle, busy, done, fail, warn."""

    _STATES = {"idle", "busy", "done", "fail", "warn"}

    def __init__(self, text: str = "", state: str = "idle", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("chip")
        self.set_state(state)

    def set_state(self, state: str) -> None:
        if state not in self._STATES:
            state = "idle"
        self.setProperty("state", state)
        style = self.style()
        style.unpolish(self)
        style.polish(self)


class EmptyState(QFrame):
    """Neutral placeholder card with a short explanation and optional action."""

    def __init__(
        self,
        text: str,
        action_text: str = "",
        action=None,
        parent: QWidget | None = None,
        icon_name: str = "info",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("emptyStateCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        self.emblem = None
        try:
            from aura.ui.widgets.depth_empty import DepthEmblem

            self.emblem = DepthEmblem(icon_name, size=52, parent=self)
            layout.addWidget(self.emblem, 0, Qt.AlignmentFlag.AlignHCenter)
        except Exception:
            self.emblem = None
        self.label = QLabel(text)
        self.label.setObjectName("emptyState")
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.label)
        self.action_button: QPushButton | None = None
        if action_text and action is not None:
            self.action_button = QPushButton(action_text)
            self.action_button.setObjectName("compactButton")
            self.action_button.setProperty("secondary", True)
            self.action_button.clicked.connect(action)
            layout.addWidget(self.action_button, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)

    def set_text(self, text: str) -> None:
        self.label.setText(text)
