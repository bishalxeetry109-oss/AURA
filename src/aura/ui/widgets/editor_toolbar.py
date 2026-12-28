"""Workspace context bar above the editor groups (main-section chrome).

The left side identifies the active file — a live beacon, its type icon, the
file name, its relative folder and a language badge. The right side holds the
editor actions grouped into quiet glass capsules. Every button maps to an
existing MainWindow action; the bar adds no new editor behaviour, only a single
coherent header for the main workbench.
"""
from __future__ import annotations

import math

from aura.ui.qt import (
    QColor,
    QElapsedTimer,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QPointF,
    QRadialGradient,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QToolButton,
    QWidget,
)
from aura.ui.theme.tokens import accent_color, muted_color
from aura.ui.widgets.file_icons import file_icon, ui_icon
from aura.ui.widgets.primitives import sheen_animation, sheen_duration_for


class _Beacon(QWidget):
    """Glossy accent orb with a slow breathing halo marking the live editor."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("editorToolbarBeacon")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedSize(14, 14)
        self._animated = True
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._tick)

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        self._phase = 0.0
        if self._animated and self.isVisible():
            self._clock.restart()
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def is_animating(self) -> bool:
        return bool(self._timer.isActive())

    def set_phase(self, value: float) -> None:
        self._phase = float(value)
        self.update()

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._clock.restart()
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        accent = QColor(accent_color())
        breath = 0.5 + 0.5 * math.sin(self._phase * 1.6) if self._animated else 0.4
        center = QPointF(7.0, 7.0)

        halo = QRadialGradient(center, 7.0)
        core = QColor(accent)
        core.setAlphaF(0.24 + 0.30 * breath)
        edge = QColor(accent)
        edge.setAlphaF(0.0)
        halo.setColorAt(0.0, core)
        halo.setColorAt(1.0, edge)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, 7.0, 7.0)

        orb = QRadialGradient(QPointF(5.9, 5.8), 4.2)
        orb.setColorAt(0.0, accent.lighter(165))
        orb.setColorAt(0.6, accent)
        orb.setColorAt(1.0, accent.darker(125))
        painter.setBrush(orb)
        painter.drawEllipse(center, 3.0, 3.0)

        painter.setBrush(QColor(255, 255, 255, 150 + int(70 * breath)))
        painter.drawEllipse(QPointF(6.1, 5.9), 1.0, 1.0)
        painter.end()


class _SheenToolButton(QToolButton):
    """Toolbar action button with the shared diagonal hover sheen."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._sheen = 0.0
        self._sheen_anim = sheen_animation(self)
        self._sheen_anim.valueChanged.connect(self._on_sheen)

    def _on_sheen(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def sheen_level(self) -> float:
        return float(self._sheen)

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        host = self.window()
        if getattr(host, "_motion_ok", True):
            self._sheen_anim.stop()
            self._sheen_anim.setDuration(sheen_duration_for())
            self._sheen = 0.0
            self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._sheen_anim.stop()
        self._sheen = 0.0
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        t = self._sheen
        if t <= 0.0 or t >= 0.999:
            return
        fade = math.sin(math.pi * t)
        if fade <= 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        body = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(body, 7.0, 7.0)
        painter.setClipPath(path)
        band = max(12.0, body.width() * 0.32)
        x = body.left() - band + (body.width() + band * 2.0) * t
        grad = QLinearGradient(x - band, body.top(), x + band, body.bottom())
        grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        grad.setColorAt(0.5, QColor(255, 255, 255, int(64 * fade)))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRect(body)
        painter.end()


class EditorToolbar(QFrame):
    """Context bar: active-file identity on the left, grouped tools on the right."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("editorToolbar")
        self.setFixedHeight(34)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(10, 3, 10, 3)
        self._layout.setSpacing(8)
        self._buttons: dict[str, QToolButton] = {}
        self._button_icons: dict[str, tuple[str, int]] = {}
        self._groups: list[QFrame] = []
        self._group_layout: QHBoxLayout | None = None
        self._context_path = ""

        self._beacon = _Beacon(self)
        self._layout.addWidget(self._beacon)

        self._icon = QLabel(self)
        self._icon.setObjectName("editorToolbarIcon")
        self._icon.setFixedSize(16, 16)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._layout.addWidget(self._icon)

        self.breadcrumb_spacer = QLabel("Editor", self)
        self.breadcrumb_spacer.setObjectName("editorToolbarLabel")
        self._layout.addWidget(self.breadcrumb_spacer)

        self._path_label = QLabel("", self)
        self._path_label.setObjectName("editorToolbarPath")
        self._path_label.hide()
        self._layout.addWidget(self._path_label)

        self._badge = QLabel("", self)
        self._badge.setObjectName("editorToolbarBadge")
        self._badge.hide()
        self._layout.addWidget(self._badge)

        self._layout.addStretch(1)
        self._set_generic_icon("files")

    # -- identity -------------------------------------------------------
    def _set_generic_icon(self, name: str) -> None:
        icon = ui_icon(name, muted_color(), size=14)
        self._icon.setPixmap(QPixmap() if icon.isNull() else icon.pixmap(14, 14))

    def set_context(self, name: str, detail: str = "", badge: str = "", path: str = "") -> None:
        """Show the active file's identity; pass empty strings for the start state."""
        self.breadcrumb_spacer.setText(name or "Editor")
        self._path_label.setText(detail or "")
        self._path_label.setVisible(bool(detail))
        self._badge.setText(badge or "")
        self._badge.setVisible(bool(badge))
        self._context_path = path or ""
        if self._context_path:
            icon = file_icon(self._context_path, 16)
            self._icon.setPixmap(QPixmap() if icon.isNull() else icon.pixmap(16, 16))
        else:
            self._set_generic_icon("files")

    def context_text(self) -> tuple[str, str, str]:
        return (
            self.breadcrumb_spacer.text(),
            self._path_label.text() if not self._path_label.isHidden() else "",
            self._badge.text() if not self._badge.isHidden() else "",
        )

    def set_label(self, text: str) -> None:
        self.breadcrumb_spacer.setText(text)

    # -- action groups --------------------------------------------------
    def add_group(self) -> QFrame:
        """Open a capsule that subsequent buttons are laid into."""
        group = QFrame(self)
        group.setObjectName("editorToolGroup")
        group.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(group)
        layout.setContentsMargins(3, 2, 3, 2)
        layout.setSpacing(1)
        self._layout.addWidget(group)
        self._groups.append(group)
        self._group_layout = layout
        return group

    def end_group(self) -> None:
        self._group_layout = None

    def _target_layout(self) -> QHBoxLayout:
        return self._group_layout if self._group_layout is not None else self._layout

    def add_button(
        self,
        key: str,
        icon_name: str,
        tooltip: str,
        callback,
        *,
        checkable: bool = False,
    ) -> QToolButton:
        btn = _SheenToolButton(self)
        btn.setObjectName("editorToolButton")
        btn.setToolTip(tooltip)
        btn.setAccessibleName(tooltip)
        btn.setAutoRaise(True)
        btn.setCheckable(checkable)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedSize(24, 24)
        btn.setIconSize(QSize(14, 14))
        icon = ui_icon(icon_name, muted_color(), size=14)
        if icon is not None and not icon.isNull():
            btn.setIcon(icon)
            self._button_icons[key] = (icon_name, 14)
        else:
            btn.setText(key[:1].upper())
        btn.clicked.connect(callback)
        target = self._target_layout()
        target.addWidget(btn)
        self._buttons[key] = btn
        return btn

    def add_separator(self) -> None:
        sep = QFrame(self)
        sep.setObjectName("editorToolbarSeparator")
        sep.setFixedSize(1, 14)
        target = self._target_layout()
        target.addSpacing(3)
        target.addWidget(sep)
        target.addSpacing(3)

    def button(self, key: str) -> QToolButton | None:
        return self._buttons.get(key)

    def set_button_checked(self, key: str, checked: bool) -> None:
        btn = self._buttons.get(key)
        if btn is not None and btn.isCheckable():
            btn.setChecked(bool(checked))

    def button_checked(self, key: str) -> bool:
        btn = self._buttons.get(key)
        return bool(btn is not None and btn.isCheckable() and btn.isChecked())

    def refresh_icons(self) -> None:
        """Re-tint glyphs after a theme switch (icons bake the palette at build)."""
        color = muted_color()
        for key, (icon_name, size) in self._button_icons.items():
            btn = self._buttons.get(key)
            if btn is None:
                continue
            icon = ui_icon(icon_name, color, size=size)
            if icon is not None and not icon.isNull():
                btn.setIcon(icon)
        if self._context_path:
            icon = file_icon(self._context_path, 16)
            self._icon.setPixmap(QPixmap() if icon.isNull() else icon.pixmap(16, 16))
        else:
            self._set_generic_icon("files")
        self._beacon.update()

    def set_motion_enabled(self, enabled: bool) -> None:
        """Start or stop the beacon's breathing halo."""
        self._beacon.set_animated(enabled)

    def beacon(self) -> _Beacon:
        return self._beacon
