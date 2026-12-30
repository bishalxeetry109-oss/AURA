"""VS Code-style Outline view: symbols of the active editor."""
from __future__ import annotations

from aura.ui.qt import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSize,
    Qt,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.sidebar_3d import CompactRowDelegate

_OutlineItemDelegate = CompactRowDelegate

_KIND_GLYPHS = {
    "class": "\u25c6",
    "interface": "\u25c7",
    "struct": "\u25c6",
    "trait": "\u25c7",
    "enum": "\u25c6",
    "function": "\u0192",
    "method": "\u0192",
    "const": "\u2022",
    "variable": "\u2022",
}


class OutlineView(QWidget):
    """Collapsible list of the active file's symbols; click jumps to line."""

    symbol_activated = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("outlineSection")
        self._collapsed = False
        self._symbols: list[tuple[str, str, int, str]] = []
        self._last_highlight_line = -1

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        header_row = QWidget(self)
        header_row.setObjectName("outlineHeaderRow")
        h = QHBoxLayout(header_row)
        h.setContentsMargins(6, 1, 8, 1)
        h.setSpacing(2)
        self.header_button = QToolButton(header_row)
        self.header_button.setObjectName("outlineHeader")
        self.header_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_button.setToolTip("Toggle Outline")
        self.header_button.clicked.connect(self._toggle_collapsed)
        h.addWidget(self.header_button)
        h.addStretch(1)
        self.count_label = QLabel("", header_row)
        self.count_label.setObjectName("outlineCount")
        h.addWidget(self.count_label)
        lay.addWidget(header_row)

        self.filter_edit = QLineEdit(self)
        self.filter_edit.setObjectName("outlineFilter")
        self.filter_edit.setPlaceholderText("Filter symbols…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._apply_filter)
        lay.addWidget(self.filter_edit)

        self.list = QListWidget(self)
        self.list.setObjectName("outlineList")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setIconSize(QSize(14, 14))
        self.list.setMouseTracking(True)
        self.list.setItemDelegate(_OutlineItemDelegate(self.list))
        self.list.itemClicked.connect(self._on_item_clicked)
        self.list.itemActivated.connect(self._on_item_clicked)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._scroll_shade = ScrollEdgeShade(self.list)
        lay.addWidget(self.list)
        self.setVisible(False)

    def _toggle_collapsed(self) -> None:
        collapsed = not self._collapsed
        if collapsed:
            from aura.ui.widgets.section_motion import play_collapse_ghost

            play_collapse_ghost(self.parentWidget() or self.window(), self.list)
        self._collapsed = collapsed
        self.list.setVisible(not self._collapsed)
        self._refresh_header()

    def _refresh_header(self) -> None:
        chevron = "\u25b8" if self._collapsed else "\u25be"
        self.header_button.setText(f"{chevron}  OUTLINE")
        visible = self.list.count()
        if self._symbols and visible != len(self._symbols):
            self.count_label.setText(f"{visible}/{len(self._symbols)}")
        else:
            self.count_label.setText(str(len(self._symbols)) if self._symbols else "")

    def _apply_filter(self, *_args) -> None:
        query = self.filter_edit.text().strip().lower()
        self.list.clear()
        self._last_highlight_line = -1
        for kind, name, line, signature in self._symbols:
            haystack = f"{name} {signature} {kind}".lower()
            if query and query not in haystack:
                continue
            indent = "    " if kind == "method" else ""
            glyph = _KIND_GLYPHS.get(kind, "\u2022")
            item = QListWidgetItem(f"{glyph}  {indent}{name}   :{line}")
            item.setData(Qt.ItemDataRole.UserRole, line)
            item.setToolTip(f"{signature}\nLine {line}")
            self.list.addItem(item)
        self._refresh_header()

    def set_symbols(self, symbols: list[tuple[str, str, int, str]]) -> None:
        """Populate from ``(kind, name, line, signature)`` tuples."""
        if symbols == self._symbols:
            return
        self._symbols = list(symbols)
        self._apply_filter()
        self.setVisible(bool(self._symbols))
        self._refresh_header()

    def highlight_line(self, line: int) -> None:
        target = int(line)
        if target == self._last_highlight_line:
            return
        self._last_highlight_line = target
        best_row = -1
        best_line = -1
        for row in range(self.list.count()):
            item = self.list.item(row)
            symbol_line = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(symbol_line, int) and symbol_line <= target and symbol_line >= best_line:
                best_line = symbol_line
                best_row = row
        if best_row >= 0 and self.list.currentRow() != best_row:
            self.list.setCurrentRow(best_row)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        line = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(line, int) and line > 0:
            self.symbol_activated.emit(line)
