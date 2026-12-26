"""3D empty-state visual for dock panels.

A small faceted glass diamond replaces the flat “nothing here yet” text. The
widget is pointer-transparent and never participates in layout hit testing, so
it can sit over a table or tree viewport without disturbing selection.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QBrush,
    QColor,
    QLabel,
    QLinearGradient,
    QPainter,
    QPen,
    QPointF,
    QPolygonF,
    QRadialGradient,
    QRectF,
    QSize,
    QSizePolicy,
    Qt,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.file_icons import ui_icon

_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")


def _aurora(tokens: dict[str, Any]) -> tuple[str, str, str]:
    colors = tokens.get("aurora")
    if isinstance(colors, (list, tuple)) and len(colors) >= 3:
        return (str(colors[0]), str(colors[1]), str(colors[2]))
    return _DEFAULT_AURORA


def _is_light(tokens: dict[str, Any]) -> bool:
    return QColor(str(tokens.get("bg") or "#121316")).lightness() > 128


class DepthEmblem(QWidget):
    """Static extruded glass diamond with a themed line icon."""

    def __init__(
        self,
        icon_name: str = "search",
        tokens: dict[str, Any] | None = None,
        size: int = 64,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._tokens = dict(tokens or active_tokens())
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or active_tokens())
        self.update()

    def set_icon_name(self, icon_name: str) -> None:
        if icon_name != self._icon_name:
            self._icon_name = icon_name
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        light = _is_light(self._tokens)
        aurora = _aurora(self._tokens)
        r = min(w, h) * 0.335
        thickness = r * 0.28

        halo = QRadialGradient(QPointF(cx, cy), r * 2.3)
        c0 = QColor(aurora[1])
        c0.setAlphaF(0.22 if light else 0.26)
        c1 = QColor(aurora[0])
        c1.setAlphaF(0.10)
        c2 = QColor(aurora[2])
        c2.setAlphaF(0.0)
        halo.setColorAt(0.0, c0)
        halo.setColorAt(0.55, c1)
        halo.setColorAt(1.0, c2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(QPointF(cx, cy), r * 2.3, r * 2.3)

        shadow = QRadialGradient(QPointF(cx, cy + r * 1.25), r * 1.1)
        shadow.setColorAt(0.0, QColor(0, 0, 0, 64 if not light else 26))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(shadow))
        painter.drawEllipse(QPointF(cx, cy + r * 1.25), r * 1.1, r * 0.32)

        top = QPointF(cx, cy - r * 1.12)
        right = QPointF(cx + r * 1.12, cy)
        bottom = QPointF(cx, cy + r * 1.12)
        left = QPointF(cx - r * 1.12, cy)
        front = QPolygonF([top, right, bottom, left])

        # Extruded lower-right faces.
        back = QPolygonF([p + QPointF(0.0, thickness) for p in front])
        side_right = QPolygonF([right, back[1], back[2], bottom])
        side_left = QPolygonF([bottom, back[2], back[3], left])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(aurora[2]).darker(155))
        painter.drawPolygon(side_right)
        painter.setBrush(QColor(aurora[1]).darker(175))
        painter.drawPolygon(side_left)
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.drawPolygon(back)

        fill = QLinearGradient(top, bottom)
        fill.setColorAt(0.0, QColor(aurora[0]).lighter(155))
        fill.setColorAt(0.45, QColor(aurora[0]))
        fill.setColorAt(0.76, QColor(aurora[1]))
        fill.setColorAt(1.0, QColor(aurora[2]).darker(120))
        painter.setBrush(QBrush(fill))
        painter.setPen(QPen(QColor(255, 255, 255, 118 if not light else 180), 1.0))
        painter.drawPolygon(front)

        # Top-left facet catches the room light.
        facet = QPolygonF([top, left, QPointF(cx, cy)])
        facet_fill = QLinearGradient(top, QPointF(cx, cy))
        facet_fill.setColorAt(0.0, QColor(255, 255, 255, 72))
        facet_fill.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(facet_fill))
        painter.drawPolygon(facet)

        inset = r * 0.66
        icon_box = QRectF(cx - inset, cy - inset, inset * 2.0, inset * 2.0)
        icon = ui_icon(self._icon_name, "#ffffff", size=max(16, int(r * 0.95)))
        if not icon.isNull():
            icon.paint(painter, icon_box.toRect(), Qt.AlignmentFlag.AlignCenter)
        painter.end()


class DepthEmptyState(QWidget):
    """Emblem, title and one line of guidance for an empty dock pane."""

    def __init__(
        self,
        icon_name: str = "search",
        title: str = "",
        subtitle: str = "",
        tokens: dict[str, Any] | None = None,
        parent: QWidget | None = None,
        emblem_size: int = 64,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("depthEmptyState")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._tokens = dict(tokens or active_tokens())

        compact = emblem_size < 48
        layout = QVBoxLayout(self)
        if compact:
            layout.setContentsMargins(12, 4, 12, 4)
        else:
            layout.setContentsMargins(18, 10, 18, 12)
        layout.setSpacing(2 if compact else 5)
        self.emblem = DepthEmblem(icon_name, self._tokens, size=emblem_size, parent=self)
        layout.addWidget(self.emblem, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title = QLabel(title, self)
        self.title.setObjectName("depthEmptyTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        layout.addWidget(self.title)
        self.subtitle = QLabel(subtitle, self)
        self.subtitle.setObjectName("depthEmptySubtitle")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or active_tokens())
        self.emblem.set_tokens(self._tokens)

    def set_content(self, title: str, subtitle: str = "", icon_name: str = "") -> None:
        if self.title.text() != title:
            self.title.setText(title)
        if self.subtitle.text() != subtitle:
            self.subtitle.setText(subtitle)
        if icon_name:
            self.emblem.set_icon_name(icon_name)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return self.layout().sizeHint() if self.layout() is not None else super().sizeHint()
