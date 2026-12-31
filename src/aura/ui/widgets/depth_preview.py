"""Live miniature of the ambient 3D room for the Settings depth control."""
from __future__ import annotations

import math
import time

from aura.ui.motion import decorative_update
from aura.ui.qt import (
    QColor,
    QPainter,
    QPainterPath,
    QPen,
    QRectF,
    QSize,
    QSizePolicy,
    Qt,
    QTimer,
    QWidget,
    Signal,
)
from aura.ui.theme.palettes import with_accent
from aura.ui.theme.tokens import resolve_theme, tokens_for
from aura.ui.widgets.ambient_backdrop import paint_ambient
from aura.ui.widgets.foreground_atmosphere import paint_foreground_atmosphere


class DepthPreview(QWidget):
    """Rounded live stage previewing the current theme and Depth Level."""

    clicked = Signal()

    def __init__(
        self,
        theme: str = "dark",
        depth_scale: float = 1.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("depthPreview")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedHeight(86)
        self.setMinimumWidth(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._theme = resolve_theme(theme)
        self._accent = ""
        self._tokens = tokens_for(self._theme)
        self._depth_scale = max(0.4, min(1.6, float(depth_scale)))
        self._animated = True
        self._phase = 0.0
        self._started = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(66)
        self._timer.timeout.connect(self._tick)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to cycle 3D depth: Subtle, Balanced, Cinematic")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("3D depth preview — press Enter to cycle depth level")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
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

    def set_theme(self, theme: str) -> None:
        name = resolve_theme(theme)
        if name == self._theme:
            return
        self._theme = name
        palette = tokens_for(name)
        self._tokens = with_accent(palette, self._accent) if self._accent else palette
        self.update()

    def set_accent(self, accent: str) -> None:
        accent = str(accent or "")
        if accent == self._accent:
            return
        self._accent = accent
        palette = tokens_for(self._theme)
        self._tokens = with_accent(palette, accent) if accent else palette
        self.update()

    def set_depth_scale(self, scale: float) -> None:
        scale = max(0.4, min(1.6, float(scale)))
        if abs(scale - self._depth_scale) < 0.001:
            return
        self._depth_scale = scale
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if not self._animated:
            self._timer.stop()
            self._phase = 0.0
        elif self.isVisible():
            self._started = time.monotonic()
            self._timer.start()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._started = time.monotonic()
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def _tick(self) -> None:
        self._phase = time.monotonic() - self._started
        if decorative_update(self):
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(260, 86)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        card = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        clip = QPainterPath()
        clip.addRoundedRect(card, 13.0, 13.0)
        painter.save()
        painter.setClipPath(clip)
        parallax = (math.sin(self._phase * 0.4) * 0.25, 0.0) if self._animated else (0.0, 0.0)
        paint_ambient(
            painter,
            self.rect(),
            self._theme,
            phase=self._phase if self._animated else None,
            parallax=parallax,
            intensity=self._depth_scale,
        )
        paint_foreground_atmosphere(
            painter,
            self.rect(),
            self._theme,
            self._phase if self._animated else 0.0,
            self._tokens,
            parallax,
            self._depth_scale,
            False,
            1.0,
            self._depth_scale,
        )
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 38), 1.0))
        painter.drawPath(clip)
        if self.hasFocus():
            focus = QColor(str(self._tokens.get("accent_soft") or self._tokens.get("accent") or "#8aabf9"))
            focus.setAlphaF(0.92)
            painter.setPen(QPen(focus, 1.6))
            painter.drawPath(clip)
        accent = QColor(str(self._tokens.get("accent_soft") or self._tokens.get("accent") or "#8aabf9"))
        caption = "Subtle" if self._depth_scale <= 0.7 else "Cinematic" if self._depth_scale >= 1.2 else "Balanced"
        font = painter.font()
        font.setPixelSize(10)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(accent.red(), accent.green(), accent.blue(), 215))
        painter.drawText(
            card.adjusted(10.0, 7.0, -11.0, 0.0),
            int(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight),
            f"{caption} · {self._depth_scale:.2f}×",
        )
        painter.end()
