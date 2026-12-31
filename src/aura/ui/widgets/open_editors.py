"""VS Code-style 'Open Editors' sidebar section.

Lists the tabs of an editor group above the file tree with a dirty dot and
an inline close button, mirroring the Explorer's OPEN EDITORS view.
"""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import (
    QEasingCurve,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPainter,
    QPen,
    QRectF,
    QSize,
    Qt,
    QToolButton,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens, muted_color
from aura.ui.widgets.file_icons import file_icon, ui_icon
from aura.ui.widgets.sidebar_3d import paint_glass_slab, qcolor, rounded_path, with_alpha


class _OpenEditorRow(QWidget):
    close_requested = Signal(int)
    activated = Signal(int)

    def __init__(self, tab_index: int, path: str, dirty: bool, active: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tab_index = tab_index
        self._active = bool(active)
        self._hover = 0.0
        self._sheen: float | None = None
        self.setObjectName("openEditorRow")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("active", "true" if active else "false")
        self.setAccessibleName(f"Open editor: {Path(path).name if path else 'Untitled'}")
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
        lay.setContentsMargins(4, 1, 2, 1)
        lay.setSpacing(6)

        icon = QLabel(self)
        icon.setFixedSize(16, 16)
        pixmap = file_icon(path or "Untitled", 16).pixmap(16, 16)
        if not pixmap.isNull():
            icon.setPixmap(pixmap)
        lay.addWidget(icon)

        name = Path(path).name if path else "Untitled"
        self.name_label = QLabel(name, self)
        self.name_label.setObjectName("openEditorName")
        self.name_label.setToolTip(path or name)
        self.name_label.setMinimumWidth(0)
        lay.addWidget(self.name_label, 1)

        self.dirty_label = QLabel("●", self)
        self.dirty_label.setObjectName("openEditorDirty")
        self.dirty_label.setToolTip("Unsaved changes")
        self.dirty_label.setVisible(dirty)
        lay.addWidget(self.dirty_label)

        self.close_button = QToolButton(self)
        self.close_button.setObjectName("openEditorClose")
        close_icon = ui_icon("close", muted_color(), 12)
        if close_icon.isNull():
            self.close_button.setText("✕")
        else:
            self.close_button.setIcon(close_icon)
            self.close_button.setIconSize(QSize(12, 12))
        self.close_button.setToolTip(f"Close {name}")
        self.close_button.setAccessibleName(f"Close {name}")
        self.close_button.setAutoRaise(True)
        self.close_button.setFixedSize(18, 18)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.clicked.connect(lambda: self.close_requested.emit(self._tab_index))
        lay.addWidget(self.close_button)

    def set_active(self, active: bool) -> None:
        active = bool(active)
        if active == self._active:
            return
        self._active = active
        self.setProperty("active", "true" if active else "false")
        self.update()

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
        tokens = active_tokens()
        body = paint_glass_slab(
            painter,
            QRectF(self.rect()),
            tokens,
            radius=8.0,
            lift=self._hover,
            active=self._active,
            sheen=None if self._active else self._sheen,
        )
        if self.hasFocus():
            painter.setPen(QPen(with_alpha(qcolor(tokens.get("accent"), "#6c94f5"), 0.85), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(rounded_path(body.adjusted(1.0, 1.0, -1.0, -1.0), 7.0))

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusOutEvent(event)
        self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self._tab_index)
            event.accept()
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.close_requested.emit(self._tab_index)
            event.accept()
            return
        super().keyPressEvent(event)


class OpenEditorsView(QWidget):
    """Collapsible list of the tabs open in the primary editor group."""

    editor_activated = Signal(int)
    editor_close_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("openEditorsSection")
        self._entries: list[tuple[int, str, bool, bool]] = []
        self._collapsed = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        header_row = QWidget(self)
        header_row.setObjectName("openEditorsHeaderRow")
        h = QHBoxLayout(header_row)
        h.setContentsMargins(6, 1, 8, 1)
        h.setSpacing(2)
        self.header_button = QToolButton(header_row)
        self.header_button.setObjectName("openEditorsHeader")
        self.header_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_button.setToolTip("Toggle Open Editors")
        self.header_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header_button.setIconSize(QSize(12, 12))
        self.header_button.clicked.connect(self._toggle_collapsed)
        h.addWidget(self.header_button)
        h.addStretch(1)
        self.count_label = QLabel("", header_row)
        self.count_label.setObjectName("openEditorsCount")
        h.addWidget(self.count_label)
        lay.addWidget(header_row)

        self.list = QListWidget(self)
        self.list.setObjectName("openEditorsList")
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setUniformItemSizes(False)
        self.list.setIconSize(QSize(14, 14))
        self.list.itemClicked.connect(self._on_item_clicked)
        self.list.itemActivated.connect(self._on_item_clicked)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._scroll_shade = ScrollEdgeShade(self.list)
        lay.addWidget(self.list)
        self._refresh_header()
        self.setVisible(False)

    def _toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        previous = self._collapsed
        self._collapsed = bool(collapsed)
        if self._collapsed and not previous:
            self._play_collapse_ghost()
        self.list.setVisible(not self._collapsed)
        self._refresh_header()

    def _play_collapse_ghost(self) -> None:
        from aura.ui.widgets.section_motion import play_collapse_ghost

        play_collapse_ghost(self.parentWidget() or self.window(), self.list)

    def is_collapsed(self) -> bool:
        return self._collapsed

    def _refresh_header(self) -> None:
        self.header_button.setText("OPEN EDITORS")
        icon = ui_icon("chevron_right" if self._collapsed else "chevron_down", muted_color(), 12)
        if not icon.isNull():
            self.header_button.setIcon(icon)
        self.count_label.setText(str(len(self._entries)) if self._entries else "")

    def set_editors(self, entries: list[tuple[int, str, bool, bool]]) -> None:
        """Populate from ``(tab_index, path, dirty, active)`` tuples."""
        if entries == self._entries:
            return
        simple = [(tab_index, path, dirty) for tab_index, path, dirty, _active in entries]
        previous_simple = [
            (tab_index, path, dirty) for tab_index, path, dirty, _active in self._entries
        ]
        # Switching tabs only changes the active flag: update rows in place
        # instead of rebuilding every row widget on each tab switch.
        if simple == previous_simple and len(getattr(self, "_rows", ())) == len(entries):
            self._entries = list(entries)
            self._apply_active_rows(entries)
            return
        self._entries = list(entries)
        self.list.clear()
        self._rows: list[tuple[QListWidgetItem, _OpenEditorRow]] = []
        self._sync_list_height()
        for tab_index, path, dirty, active in self._entries:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, tab_index)
            row = _OpenEditorRow(tab_index, path, dirty, active, self.list)
            row.close_requested.connect(self.editor_close_requested.emit)
            row.activated.connect(self.editor_activated.emit)
            item.setSizeHint(QSize(0, 24))
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
            self._rows.append((item, row))
            if active:
                self.list.setCurrentItem(item)
        self.setVisible(bool(self._entries))
        self._refresh_header()

    def _apply_active_rows(self, entries: list[tuple[int, str, bool, bool]]) -> None:
        for (item, row), entry in zip(getattr(self, "_rows", ()), entries, strict=False):
            active = bool(entry[3])
            row.set_active(active)
            if active:
                self.list.setCurrentItem(item)

    def _sync_list_height(self) -> None:
        """Hug the list height to its rows (VS Code caps at six visible)."""
        rows = min(len(self._entries), 6)
        self.list.setFixedHeight(rows * 24 + 4 if rows else 0)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        index = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(index, int):
            self.editor_activated.emit(index)
