"""VS Code-style Keyboard Shortcuts editor."""
from __future__ import annotations

from aura.ui.qt import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QKeySequence,
    QLabel,
    QLineEdit,
    QPushButton,
    Qt,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.sidebar_3d import CompactRowDelegate


class ShortcutCaptureEdit(QLineEdit):
    """Reads a key chord and shows it in portable keybinding notation."""

    captured = Signal(str)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
        ):
            return
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.setText("")
            self.captured.emit("")
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            event.ignore()
            return
        sequence = QKeySequence(event.keyCombination()).toString(
            QKeySequence.SequenceFormat.PortableText
        )
        self.setText(sequence)
        self.captured.emit(sequence)
        event.accept()


class KeybindingsDialog(QDialog):
    """Searchable command/keybinding table with inline capture."""

    shortcut_changed = Signal(str, str)  # command_id, portable sequence

    def __init__(self, entries: list[tuple[str, str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("keybindingsDialog")
        self.setWindowTitle("Keyboard Shortcuts")
        self.resize(760, 560)
        self._entries = {
            cid: (label, shortcut) for cid, label, shortcut in entries
        }
        self._editing_id = ""
        self._build_ui()
        self._populate()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        try:
            from aura.ui.motion import fade_window, motion_allowed

            parent = self.parentWidget()
            config_service = getattr(getattr(parent, "state", None), "config_service", None)
            if motion_allowed(config_service):
                fade_window(self, 150)
        except Exception:
            pass

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        header = QFrame(self)
        header.setObjectName("keybindingsHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 2)
        header_layout.setSpacing(10)
        header_text = QVBoxLayout()
        header_text.setSpacing(1)
        title = QLabel("Keyboard Shortcuts", header)
        title.setObjectName("dialogTitle")
        header_text.addWidget(title)
        self.subtitle = QLabel(
            f"{len(self._entries)} commands · double-click a row to record a new combo",
            header,
        )
        self.subtitle.setObjectName("keybindingsSubtitle")
        header_text.addWidget(self.subtitle)
        header_layout.addLayout(header_text, 1)
        layout.addWidget(header)

        self.search_edit = QLineEdit(self)
        self.search_edit.setObjectName("keybindingsSearch")
        self.search_edit.setPlaceholderText("Type to search commands\u2026")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._populate)
        layout.addWidget(self.search_edit)

        self.tree = QTreeWidget(self)
        self.tree.setObjectName("keybindingsTree")
        self.tree.setMouseTracking(True)
        self.tree.setItemDelegate(CompactRowDelegate(self.tree))
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Command", "Keybinding"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(False)
        self.tree.setIndentation(0)
        self.tree.setColumnWidth(0, 470)
        self.tree.header().setStretchLastSection(True)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.tree, 1)

        capture_row = QWidget(self)
        capture_row.setObjectName("keybindingsCaptureRow")
        h = QHBoxLayout(capture_row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.capture_label = QLabel("Press desired key combination, then Enter", capture_row)
        self.capture_label.setObjectName("keybindingsCaptureLabel")
        h.addWidget(self.capture_label, 1)
        self.capture_edit = ShortcutCaptureEdit(capture_row)
        self.capture_edit.setObjectName("keybindingsCapture")
        self.capture_edit.setReadOnly(False)
        self.capture_edit.setVisible(False)
        self.capture_edit.returnPressed.connect(self._commit_capture)
        self.capture_edit.captured.connect(self._on_captured)
        h.addWidget(self.capture_edit)
        self.apply_capture_button = QPushButton("Apply", capture_row)
        self.apply_capture_button.setObjectName("compactButton")
        self.apply_capture_button.setVisible(False)
        self.apply_capture_button.clicked.connect(self._commit_capture)
        h.addWidget(self.apply_capture_button)
        layout.addWidget(capture_row)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.reset_button = QPushButton("Reset Selected", self)
        self.reset_button.setObjectName("compactButton")
        self.reset_button.clicked.connect(self._reset_selected)
        footer.addWidget(self.reset_button)
        close_button = QPushButton("Close", self)
        close_button.setProperty("primary", True)
        close_button.clicked.connect(self.accept)
        footer.addWidget(close_button)
        layout.addLayout(footer)

    def entries(self) -> dict[str, tuple[str, str]]:
        return dict(self._entries)

    def shortcut_for(self, command_id: str) -> str:
        return self._entries.get(command_id, ("", ""))[1]

    def _populate(self, _text: str = "") -> None:
        query = self.search_edit.text().strip().lower()
        self.tree.clear()
        for cid in sorted(self._entries, key=lambda c: self._entries[c][0].lower()):
            label, shortcut = self._entries[cid]
            if query and query not in f"{label} {shortcut}".lower():
                continue
            item = QTreeWidgetItem(self.tree, [label, shortcut or ""])
            item.setData(0, Qt.ItemDataRole.UserRole, cid)
            self.tree.addTopLevelItem(item)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        cid = item.data(0, Qt.ItemDataRole.UserRole)
        if not cid:
            return
        self._editing_id = str(cid)
        label, shortcut = self._entries[self._editing_id]
        self.capture_label.setText(f"Press shortcut for \u201c{label}\u201d, then Enter")
        self.capture_edit.setText(shortcut)
        self.capture_edit.setVisible(True)
        self.apply_capture_button.setVisible(True)
        self.capture_edit.setFocus()
        self.capture_edit.selectAll()

    def _on_captured(self, sequence: str) -> None:
        if self._editing_id:
            self.capture_label.setText(
                f"{sequence or 'Unbound'} \u2014 press Enter to apply"
            )

    def _commit_capture(self) -> None:
        sequence = self.capture_edit.text().strip()
        if self._editing_id:
            self.apply_shortcut(self._editing_id, sequence)
        self._editing_id = ""
        self.capture_edit.setVisible(False)
        self.apply_capture_button.setVisible(False)
        self.capture_label.setText("Press desired key combination, then Enter")

    def apply_shortcut(self, command_id: str, sequence: str) -> None:
        """Assign a shortcut programmatically and notify listeners."""
        if command_id not in self._entries:
            return
        sequence = sequence.strip()
        if sequence:
            for other_id, (label, other_seq) in self._entries.items():
                if other_id != command_id and other_seq == sequence:
                    self._entries[other_id] = (label, "")
        label, _ = self._entries[command_id]
        self._entries[command_id] = (label, sequence)
        self.shortcut_changed.emit(command_id, sequence)
        self._populate()

    def _reset_selected(self) -> None:
        item = self.tree.currentItem()
        if item is None:
            return
        cid = item.data(0, Qt.ItemDataRole.UserRole)
        if cid:
            self.apply_shortcut(str(cid), "")
