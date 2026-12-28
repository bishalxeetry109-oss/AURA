"""KALI Glass design-system components (Stage UI-01).

Reusable native Qt primitives that share one token-driven look: depth levels,
glass panels/cards, buttons, inputs, tabs, dividers, badges, dropdowns,
dialogs, tooltips and notifications. ``aura.ui.theme.qss.components`` styles
their object names for every theme, with or without the glass effects layer.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from aura.ui.motion import DURATIONS, easing, motion_allowed
from aura.ui.qt import (
    QColor,
    QComboBox,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSize,
    QSizePolicy,
    Qt,
    QToolButton,
    QToolTip,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.notifications import NotificationToast

ICON_SIZES: dict[str, int] = {"sm": 14, "md": 16, "lg": 18, "xl": 22}
DEPTH_LEVELS: dict[str, int] = {
    "base": 0,
    "panel": 1,
    "elevated": 2,
    "floating": 3,
    "overlay": 4,
}
GRADIENTS = ("linear", "radial", "conic")


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)


def _tone_color(tone: str) -> str:
    tokens = active_tokens()
    key = {"accent": "accent", "success": "success", "warning": "warning", "error": "error"}.get(tone, "text_muted")
    return str(tokens.get(key) or "#989aa3")


class GlassSurface(QFrame):
    """Base translucent surface with a depth level (0-4)."""

    def __init__(self, level: int = 1, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("glassPanel")
        self.set_level(level)

    def level(self) -> int:
        return int(self.property("level") or 1)

    def set_level(self, level: int) -> None:
        self.setProperty("level", str(max(1, min(4, int(level)))))
        _repolish(self)


class GlassPanel(GlassSurface):
    """Container panel with an optional title/subtitle header."""

    def __init__(
        self,
        title: str = "",
        level: int = 1,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(level=level, parent=parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(8)
        self.header: QWidget | None = None
        self.title_label: QLabel | None = None
        self.subtitle_label: QLabel | None = None
        if title:
            self.header = QWidget(self)
            header_layout = QHBoxLayout(self.header)
            header_layout.setContentsMargins(0, 0, 0, 0)
            header_layout.setSpacing(8)
            column = QVBoxLayout()
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(2)
            self.title_label = QLabel(title, self.header)
            self.title_label.setObjectName("glassPanelTitle")
            column.addWidget(self.title_label)
            self.subtitle_label = QLabel("", self.header)
            self.subtitle_label.setObjectName("glassPanelSubtitle")
            self.subtitle_label.hide()
            column.addWidget(self.subtitle_label)
            header_layout.addLayout(column, 1)
            self._header_actions = QHBoxLayout()
            self._header_actions.setSpacing(4)
            header_layout.addLayout(self._header_actions)
            root.addWidget(self.header)
        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(8)
        root.addWidget(self.body, 1)
        self._root_layout = root

    def set_title(self, title: str, subtitle: str = "") -> None:
        if self.title_label is None:
            return
        self.title_label.setText(title)
        if self.subtitle_label is not None:
            self.subtitle_label.setText(subtitle)
            self.subtitle_label.setVisible(bool(subtitle))

    def add_header_action(self, widget: QWidget) -> None:
        if hasattr(self, "_header_actions"):
            self._header_actions.addWidget(widget)

    def add_widget(self, widget: QWidget, stretch: int = 0) -> None:
        self.body_layout.addWidget(widget, stretch)


class GlassCard(QFrame):
    """Elevated card with hover illumination and an optional click signal."""

    clicked = Signal()

    def __init__(
        self,
        title: str = "",
        elevated: bool = False,
        clickable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("glassCard")
        self.setProperty("elevated", "true" if elevated else "false")
        self.setProperty("hovered", "false")
        self._clickable = bool(clickable)
        self._hover_anim: QVariantAnimation | None = None
        self._shadow: QGraphicsDropShadowEffect | None = None
        self._lift = 0.0
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(12, 10, 12, 10)
        self.layout_box.setSpacing(6)
        self.title_label: QLabel | None = None
        if title:
            self.title_label = QLabel(title, self)
            self.title_label.setObjectName("glassPanelTitle")
            self.layout_box.addWidget(self.title_label)
        if self._clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_hovered(self, hovered: bool) -> None:
        self.setProperty("hovered", "true" if hovered else "false")
        _repolish(self)
        self._animate_lift(1.0 if hovered else 0.0)

    def _animate_lift(self, target: float) -> None:
        if not motion_allowed():
            self._lift = target
            return
        if self._shadow is None:
            effect = QGraphicsDropShadowEffect(self)
            effect.setOffset(0, 0)
            effect.setBlurRadius(0)
            effect.setColor(QColor(0, 0, 0, 90))
            self._shadow = effect
            self.setGraphicsEffect(effect)
        anim = self._hover_anim
        if anim is None:
            anim = QVariantAnimation(self)
            anim.setDuration(DURATIONS["pulse"])
            anim.setEasingCurve(easing("enter"))
            anim.valueChanged.connect(self._apply_lift)
            self._hover_anim = anim
        anim.stop()
        anim.setStartValue(float(self._lift))
        anim.setEndValue(float(target))
        anim.start()

    def _apply_lift(self, value: Any) -> None:
        lift = float(value)
        self._lift = lift
        if self._shadow is not None:
            self._shadow.setBlurRadius(18.0 * lift)
            self._shadow.setOffset(0.0, 4.0 * lift)

    def lift(self) -> float:
        return self._lift

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.set_hovered(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._clickable and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)


class GlassToolbar(QFrame):
    """Compact glass toolbar row."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("glassToolbar")
        self.setFixedHeight(36)
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(8, 4, 8, 4)
        self.layout.setSpacing(6)

    def add_action(self, widget: QWidget) -> None:
        self.layout.addWidget(widget)

    def add_spacer(self) -> None:
        self.layout.addStretch(1)


class GlassButton(QPushButton):
    """Token-driven button with primary / secondary / ghost / danger variants."""

    def __init__(
        self,
        text: str = "",
        variant: str = "secondary",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setObjectName("glassButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_variant(variant)

    def set_variant(self, variant: str) -> None:
        variant = variant if variant in ("primary", "secondary", "ghost", "danger") else "secondary"
        self.setProperty("variant", variant)
        _repolish(self)


class GlassIconButton(QToolButton):
    """Icon-only glass button with tooltip and accessible name."""

    def __init__(
        self,
        icon_name: str = "",
        tooltip: str = "",
        size: str = "md",
        checkable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("glassIconButton")
        self.setAutoRaise(True)
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(28, 28)
        px = ICON_SIZES.get(size, ICON_SIZES["md"])
        self.setIconSize(QSize(px, px))
        self.set_icon(icon_name)
        if tooltip:
            self.setToolTip(tooltip)
            self.setAccessibleName(tooltip)

    def set_icon(self, icon_name: str) -> None:
        color = str(active_tokens().get("text_muted") or "#989aa3")
        icon = ui_icon(icon_name, color, size=ICON_SIZES["md"])
        if icon is not None and not icon.isNull():
            self.setIcon(icon)
        else:
            self.setText("\u2022")


class GlassInput(QLineEdit):
    """Filled glass text input."""

    def __init__(self, placeholder: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("glassInput")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setMinimumHeight(30)


class GlassTab(QPushButton):
    """Single tab in a glass tab strip."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("glassTab")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class GlassDivider(QFrame):
    """Hairline divider, horizontal or vertical."""

    def __init__(self, orientation: str = "horizontal", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("glassDivider")
        if orientation == "vertical":
            self.setFixedWidth(1)
            self.setMinimumHeight(16)
        else:
            self.setFixedHeight(1)
            self.setMinimumWidth(16)


class GlassBadge(QLabel):
    """Status badge with tones: neutral, accent, success, warning, error."""

    TONES = ("neutral", "accent", "success", "warning", "error")

    def __init__(self, text: str = "", tone: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("glassBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        tone = tone if tone in self.TONES else "neutral"
        self.setProperty("tone", tone)
        _repolish(self)

    def set_status(self, text: str, tone: str = "neutral") -> None:
        self.setText(text)
        self.set_tone(tone)


class GlassTooltip:
    """Helper around QToolTip for consistent glass tooltips."""

    @staticmethod
    def show(widget: QWidget, text: str, position: Any = None) -> None:
        if widget is None or not text:
            return
        if position is None:
            position = widget.mapToGlobal(widget.rect().center())
        QToolTip.showText(position, text, widget)


class GlassDialog(QDialog):
    """Modal dialog shell with title, body, and footer actions."""

    def __init__(
        self,
        title: str = "",
        body: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("glassDialog")
        self.setMinimumWidth(420)
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(18, 16, 18, 14)
        self._root.setSpacing(10)
        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("glassDialogTitle")
        self._root.addWidget(self.title_label)
        self.body_label = QLabel(body, self)
        self.body_label.setObjectName("glassDialogBody")
        self.body_label.setWordWrap(True)
        self.body_label.setVisible(bool(body))
        self._root.addWidget(self.body_label)
        self.content = QWidget(self)
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(8)
        self._root.addWidget(self.content)
        self.footer = QHBoxLayout()
        self.footer.setSpacing(8)
        self.footer.addStretch(1)
        self._root.addLayout(self.footer)
        self.primary_button: GlassButton | None = None
        self.secondary_button: GlassButton | None = None
        from aura.ui.widgets.living_chrome import attach_pointer_light

        self.pointer_light = attach_pointer_light(self, active_tokens())
        self.pointer_light.raise_()

    def add_action(self, text: str, *, primary: bool = False, callback=None) -> GlassButton:
        button = GlassButton(text, variant="primary" if primary else "secondary", parent=self)
        if callback is not None:
            button.clicked.connect(callback)
        self.footer.addWidget(button)
        if primary:
            self.primary_button = button
        else:
            self.secondary_button = button
        return button

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        light = getattr(self, "pointer_light", None)
        if light is not None:
            light.set_tokens(active_tokens())
            light.follow_host()
            light.raise_()
        if motion_allowed():
            from aura.ui.motion import fade_window

            fade_window(self, DURATIONS["quick"])


class GlassDropdown(QComboBox):
    """Glass combo box."""

    def __init__(self, items: Iterable[str] = (), parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("glassDropdown")
        self.setMinimumHeight(30)
        for item in items:
            self.addItem(str(item))


class GlassNotification(NotificationToast):
    """Token-styled notification card (reuses the existing toast behaviour)."""

    def __init__(
        self,
        title: str,
        body: str = "",
        *,
        kind: str = "info",
        timeout_ms: int = 5000,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(title, body, kind=kind, timeout_ms=timeout_ms, parent=parent)
        self.setObjectName("glassNotification")


class GlassPopover(QFrame):
    """Popup container for floating panels and menus."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("glassPopover")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(10, 8, 10, 8)
        self.layout_box.setSpacing(6)


def tone_color(tone: str) -> str:
    """Resolve a semantic tone name to the active palette colour."""
    return _tone_color(tone)
