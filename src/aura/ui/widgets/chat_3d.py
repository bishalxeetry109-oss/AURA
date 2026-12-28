"""Sculpted 3D surfaces for the agent chat — bubbles, tool cards, composer.

The agent dock's content surfaces used flat QSS glass: a translucent fill and a
hairline border. This module gives them the same physical material the sidebar
rail uses (``sidebar_3d.paint_glass_slab``): a layered ambient shadow, a top-lit
glass body, a gloss lobe, a specular top lip, a shaded bottom bevel and an
accent halo on hover — with a short lift + light sweep on pointer entry.

``ChatSlab`` is a QFrame whose background the widget paints itself, so the
active theme tokens stay the single source of colour and the QSS layer only
positions the content inside it.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QEasingCurve,
    QFrame,
    QPainter,
    QRectF,
    Qt,
    QVariantAnimation,
    QWidget,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.sidebar_3d import paint_glass_slab

# Room reserved around the slab body for the ambient shadow and hover lift.
SLAB_PAD = 7.0

# kind -> (radius, accent token, halo strength, resting lift)
_KINDS: dict[str, tuple[float, str, float, float]] = {
    "card": (12.0, "accent", 0.16, 0.0),
    "user": (16.0, "accent", 0.42, 0.16),
    "tool": (12.0, "accent", 0.14, 0.0),
    "error": (13.0, "error", 0.44, 0.08),
    "composer": (18.0, "accent", 0.10, 0.0),
}


def paint_chat_slab(
    painter: QPainter,
    rect: QRectF,
    tokens: dict[str, Any],
    *,
    kind: str = "card",
    state: str = "",
    lift: float = 0.0,
    sheen: float | None = None,
    pad: float = SLAB_PAD,
) -> None:
    """Paint one agent surface; ``rect`` is the widget rect, pad is inset."""
    spec = _KINDS.get(kind)
    if spec is None:
        return
    radius, accent_key, glow, rest_lift = spec
    body = QRectF(rect).adjusted(pad, pad, -pad, -pad)
    if body.width() <= 6.0 or body.height() <= 6.0:
        return
    accent = str(tokens.get(accent_key) or tokens.get("accent") or "#6c94f5")
    if state == "fail":
        accent = str(tokens.get("error") or accent)
        glow = max(glow, 0.40)
    if kind == "composer" and state == "focus":
        glow = 0.52
    running = state == "run"
    paint_glass_slab(
        painter,
        body,
        tokens,
        radius=radius,
        lift=max(float(lift), rest_lift),
        active=running,
        sheen=sheen,
        accent=accent,
        glow=glow + (0.20 if state == "focus" else 0.0),
    )


class ChatSlab(QFrame):
    """A QFrame whose glass body is painted in 3D by :func:`paint_chat_slab`."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        kind: str = "card",
        state: str = "",
        tokens: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self._kind = kind
        self._state = state
        self._tokens = dict(tokens or active_tokens())
        self._animated = True
        self._hover = 0.0
        self._sheen: float | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(460)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)

    # -- state -------------------------------------------------------------
    def kind(self) -> str:
        return self._kind

    def state(self) -> str:
        return self._state

    def set_kind(self, kind: str) -> None:
        self._kind = kind
        self.update()

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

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
            self.update()

    # -- motion ------------------------------------------------------------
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
        if self._animated and self._kind in ("user", "tool", "composer"):
            self._sheen = 0.0
            self._sheen_anim.stop()
            self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        paint_chat_slab(
            painter,
            QRectF(self.rect()),
            self._tokens,
            kind=self._kind,
            state=self._state,
            lift=self._hover,
            sheen=self._sheen,
        )
        painter.end()
