"""VS Code-style Extensions sidebar view.

Shows the extensions available in this build: configured MCP tool servers
(toggleable) and built-in capabilities (language support, Git, agent, models,
terminal, debugger).
"""
from __future__ import annotations

from aura.ui.qt import (
    QEasingCurve,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPainter,
    QRectF,
    QScrollArea,
    QSize,
    QSizePolicy,
    Qt,
    QToolButton,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens, muted_color
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.sidebar_3d import paint_glass_slab

_BUILTINS = [
    {
        "id": "builtin.python",
        "name": "Python Language Support",
        "description": "Syntax highlighting, outline symbols and LSP diagnostics for Python.",
        "badge": "Built-in",
        "icon": "agent",
    },
    {
        "id": "builtin.git",
        "name": "Git",
        "description": "Source control view, diffs and commit message generation.",
        "badge": "Built-in",
        "icon": "git_branch",
    },
    {
        "id": "builtin.agent",
        "name": "KALI Agent",
        "description": "Context-aware coding agent dock with edit review and check runs.",
        "badge": "Built-in",
        "icon": "chat",
    },
    {
        "id": "builtin.models",
        "name": "Local Models",
        "description": "Ollama and Kilo model discovery, routing and usage indicators.",
        "badge": "Built-in",
        "icon": "models",
    },
    {
        "id": "builtin.terminal",
        "name": "Integrated Terminal",
        "description": "Shell sessions, split terminals and command history.",
        "badge": "Built-in",
        "icon": "terminal",
    },
    {
        "id": "builtin.debug",
        "name": "Run and Debug",
        "description": "Run active files, gutter breakpoints and debug sections.",
        "badge": "Built-in",
        "icon": "play",
    },
]


class ExtensionCard(QFrame):

    def __init__(self, item: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self._hover = 0.0
        self._sheen: float | None = None
        self.setObjectName("extensionCard")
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
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(8)

        icon_label = QLabel(self)
        icon_label.setObjectName("extensionIcon")
        icon = ui_icon(str(item.get("icon") or "extensions"), muted_color(), 18)
        if not icon.isNull():
            icon_label.setPixmap(icon.pixmap(QSize(18, 18)))
        else:
            icon_label.setText("\u25c8")
        lay.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        text_col.addLayout(self._title_row(item))
        description = QLabel(str(item.get("description") or ""), self)
        description.setObjectName("extensionDescription")
        description.setWordWrap(True)
        text_col.addWidget(description)
        lay.addLayout(text_col, 1)

        self.action_button: QToolButton | None = None

    def _title_row(self, item: dict) -> QVBoxLayout:
        """Name over a compact badge so narrow sidebars never clip the badge."""
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        name = QLabel(str(item.get("name") or ""), self)
        name.setObjectName("extensionName")
        name.setWordWrap(True)
        col.addWidget(name)
        badge_text = str(item.get("badge") or "")
        if badge_text:
            badge = QLabel(badge_text, self)
            badge.setObjectName("extensionBadge")
            badge.setWordWrap(False)
            badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            col.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft)
        return col

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def _clear_sheen(self) -> None:
        self._sheen = None
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        self._sheen = 0.0
        self._sheen_anim.stop()
        self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        paint_glass_slab(
            painter,
            QRectF(self.rect()),
            active_tokens(),
            radius=12.0,
            lift=self._hover,
            sheen=self._sheen,
            glow=0.22 * self._hover,
        )


class ExtensionsView(QWidget):
    refresh_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("extensionsView")
        self._items: list[dict] = []
        self._cards: list[ExtensionCard] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QWidget(self)
        toolbar.setObjectName("extensionsToolbar")
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(8, 6, 8, 4)
        bar.setSpacing(4)
        self.search_edit = QLineEdit(toolbar)
        self.search_edit.setObjectName("extensionSearchInput")
        self.search_edit.setPlaceholderText("Search extensions\u2026")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)
        bar.addWidget(self.search_edit, 1)
        self.refresh_button = QToolButton(toolbar)
        self.refresh_button.setObjectName("extensionsRefreshButton")
        self.refresh_button.setToolTip("Refresh extensions")
        self.refresh_button.setAccessibleName("Refresh extensions")
        self.refresh_button.setFixedSize(22, 22)
        self.refresh_button.setAutoRaise(True)
        icon = ui_icon("refresh", muted_color(), 14)
        if not icon.isNull():
            self.refresh_button.setIcon(icon)
            self.refresh_button.setIconSize(QSize(14, 14))
        else:
            self.refresh_button.setText("\u21bb")
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        bar.addWidget(self.refresh_button)
        layout.addWidget(toolbar)

        self.count_label = QLabel("0 extensions", self)
        self.count_label.setObjectName("extensionsCount")
        layout.addWidget(self.count_label)

        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("extensionsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.container = QWidget(self.scroll)
        self.container.setObjectName("extensionsContainer")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(8, 4, 8, 8)
        self.list_layout.setSpacing(4)
        self.scroll.setWidget(self.container)
        layout.addWidget(self.scroll, 1)

        self.empty_label = QLabel("No extensions match your search.", self)
        self.empty_label.setObjectName("extensionsEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setVisible(False)
        layout.addWidget(self.empty_label)

    def set_items(self, items: list[dict]) -> None:
        self._items = list(items)
        self._rebuild()

    def refresh_from_manager(self, manager=None) -> None:
        self.set_items([dict(entry, kind="builtin", enabled=True) for entry in _BUILTINS])

    def items(self) -> list[dict]:
        return list(self._items)

    def _rebuild(self) -> None:
        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards.clear()
        query = self.search_edit.text().strip().lower()
        shown = 0
        for item in self._items:
            haystack = f"{item.get('name', '')} {item.get('description', '')} {item.get('badge', '')}".lower()
            if query and query not in haystack:
                continue
            card = ExtensionCard(item, self.container)
            self.list_layout.addWidget(card)
            self._cards.append(card)
            shown += 1
        self.list_layout.addStretch(1)
        self.count_label.setText(f"{shown} extension{'s' if shown != 1 else ''}")
        self.empty_label.setVisible(shown == 0)
        self.scroll.setVisible(shown > 0)

    def _apply_filter(self, _text: str = "") -> None:
        self._rebuild()

    def card_for(self, extension_id: str) -> ExtensionCard | None:
        for card in self._cards:
            if card.item.get("id") == extension_id:
                return card
        return None
