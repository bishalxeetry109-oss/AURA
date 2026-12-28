"""Contextual sidebar for the KALI shell.

Shows information and actions for the selected workspace. Every value is passed
in by the main window from real application state; the sidebar never invents
tasks, branches or status.
"""
from __future__ import annotations

from aura.ui.qt import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    Qt,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import muted_color as _muted_color
from aura.ui.widgets.chat_3d import SLAB_PAD, ChatSlab
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.primitives import SectionHeader

# Icon names for each workspace key
_WORKSPACE_ICONS: dict[str, str] = {
    "agent": "chat",
    "editor": "file",
    "repository": "folder",
    "terminal": "terminal",
    "git": "git_branch",
    "changes": "activity",
    "preview": "expand",
    "automation": "activity",
    "models": "models",
    "settings": "settings",
}


class ContextSidebar(QWidget):
    """Sidebar whose content follows the active workspace."""

    action_requested = Signal(str)
    file_activated = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kali-panel-3d")
        self.setAutoFillBackground(True)
        self._key = "agent"
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Title row with icon badge + section title
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.icon_badge = QLabel("")
        self.icon_badge.setObjectName("kali-chip-3d")
        self.icon_badge.setFixedSize(22, 22)
        self.icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.addWidget(self.icon_badge)
        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)
        self.header = SectionHeader("Agent")
        title_col.addWidget(self.header)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("kali-text-muted")
        self.subtitle.setWordWrap(True)
        title_col.addWidget(self.subtitle)
        title_row.addLayout(title_col, 1)
        layout.addLayout(title_row)

        # Thin separator line
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setObjectName("kali-divider")
        layout.addWidget(sep)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.body_widget = QWidget()
        self.body_widget.setObjectName("kali-panel-3d")
        self.body_widget.setAutoFillBackground(True)
        self.body = QVBoxLayout(self.body_widget)
        self.body.setContentsMargins(0, 2, 2, 0)
        self.body.setSpacing(8)
        self.body.addStretch(1)
        scroll.setWidget(self.body_widget)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._scroll_shade = ScrollEdgeShade(scroll)
        layout.addWidget(scroll, 1)

        self.footer = QLabel("")
        self.footer.setObjectName("kali-text-muted")
        self.footer.setWordWrap(True)
        layout.addWidget(self.footer)

    # -- public API ----------------------------------------------------
    def current_key(self) -> str:
        return self._key

    def set_content(
        self,
        key: str,
        title: str,
        rows: list[tuple[str, str]] | None = None,
        actions: list[tuple[str, str]] | None = None,
        files: list[str] | None = None,
        note: str = "",
        subtitle: str = "",
    ) -> None:
        self._key = key
        self.header.set_title(title)
        icon_name = _WORKSPACE_ICONS.get(key, "info")
        badge_icon = ui_icon(icon_name, _muted_color(), size=14)
        if not badge_icon.isNull():
            self.icon_badge.setPixmap(badge_icon.pixmap(14, 14))
        self.subtitle.setText(subtitle)
        self.subtitle.setVisible(bool(subtitle))
        self.footer.setText(note)
        self.footer.setVisible(bool(note))
        self._clear_body()

        # Action buttons — compact paired rows at the top
        if actions:
            for idx in range(0, len(actions), 2):
                btn_row = QHBoxLayout()
                btn_row.setSpacing(6)
                for offset, (label, action_id) in enumerate(actions[idx : idx + 2]):
                    button = QPushButton(label)
                    button.setObjectName("kali-btn-secondary-3d")
                    button.setProperty("primary" if (idx == 0 and offset == 0) else "secondary", True)
                    button.clicked.connect(
                        lambda _checked=False, aid=action_id: self.action_requested.emit(aid)
                    )
                    btn_row.addWidget(button, 1)
                btn_wrapper = QWidget()
                btn_wrapper.setLayout(btn_row)
                self.body.insertWidget(self.body.count() - 1, btn_wrapper)

        # Info card — all key/value rows in a single card
        if rows:
            card = ChatSlab(kind="card")
            card.setObjectName("kali-card-3d")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(
                12 + int(SLAB_PAD), 8 + int(SLAB_PAD), 12 + int(SLAB_PAD), 8 + int(SLAB_PAD)
            )
            card_layout.setSpacing(0)
            for i, (label, value) in enumerate(rows):
                card_layout.addWidget(self._row(label, value))
                if i < len(rows) - 1:
                    divider = QFrame()
                    divider.setFrameShape(QFrame.Shape.HLine)
                    divider.setObjectName("kali-divider")
                    card_layout.addWidget(divider)
            self.body.insertWidget(self.body.count() - 1, card)

        # File list
        if files:
            files_header = QLabel(f"OPEN FILES ({len(files)})")
            files_header.setObjectName("kali-text-muted")
            self.body.insertWidget(self.body.count() - 1, files_header)
            for path in files:
                self.body.insertWidget(self.body.count() - 1, self._file_button(path))

    def _clear_body(self) -> None:
        while self.body.count() > 1:
            item = self.body.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _row(self, label: str, value: str) -> QWidget:
        row = QWidget()
        row.setObjectName("kali-row")
        layout = QVBoxLayout(row)
        layout.setContentsMargins(0, 7, 0, 7)
        layout.setSpacing(2)
        key_label = QLabel(label.upper())
        key_label.setObjectName("kali-text-muted")
        layout.addWidget(key_label)
        value_label = QLabel(value or "—")
        value_label.setObjectName("kali-text-strong")
        value_label.setWordWrap(True)
        value_label.setTextInteractionFlags(value_label.textInteractionFlags().TextSelectableByMouse)
        layout.addWidget(value_label)
        return row

    def _file_button(self, path: str) -> QPushButton:
        from pathlib import Path

        button = QPushButton(f"  {Path(path).name}")
        button.setProperty("secondary", True)
        button.setToolTip(path)
        button.setObjectName("kali-btn-ghost-3d")
        button.clicked.connect(lambda _checked=False, p=path: self.file_activated.emit(p))
        return button

    # -- convenience ---------------------------------------------------
    def label_texts(self) -> list[str]:
        """All visible label text, used by tests and diagnostics."""
        return [w.text() for w in self.findChildren(QLabel) if w.text()]
