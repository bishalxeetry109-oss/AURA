"""Breadcrumb bar for the code editor."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import QHBoxLayout, QLabel, QMenu, Qt, QToolButton, QWidget, Signal
from aura.ui.theme.tokens import muted_color
from aura.ui.widgets.file_icons import file_icon, ui_icon


class _BreadcrumbBar(QWidget):
    """VS Code-style path + symbol breadcrumb above the editor surface."""

    symbol_activated = Signal(int)
    directory_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("breadcrumbBar")
        self.setVisible(False)
        self._symbol_provider = None
        self._cursor_line = 1
        self._symbol_button: QToolButton | None = None
        self._symbol_menu: QMenu | None = None
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(12, 2, 12, 2)
        self._row.setSpacing(4)
        self._row.addStretch(1)

    def set_symbol_provider(self, provider) -> None:
        self._symbol_provider = provider
        self._update_symbol_label()

    def set_cursor_line(self, line: int) -> None:
        target = max(1, int(line or 1))
        if target == self._cursor_line:
            return
        self._cursor_line = target
        self._update_symbol_label()

    def _symbols(self) -> list[tuple[str, int, str]]:
        provider = getattr(self, "_symbol_provider", None)
        if not callable(provider):
            return []
        try:
            return list(provider())
        except Exception:
            return []

    def _current_symbol_name(self) -> str:
        current = ""
        for name, line, _kind in self._symbols():
            if int(line) <= self._cursor_line:
                current = str(name)
            else:
                break
        return current

    def _update_symbol_label(self) -> None:
        button = getattr(self, "_symbol_button", None)
        if button is None:
            return
        name = self._current_symbol_name()
        label = name if name else "Symbols"
        if button.text() != label:
            button.setText(label)
        tooltip = (
            f"Current symbol: {name}\nClick to jump to a symbol (Ctrl+Shift+O)"
            if name
            else "Go to Symbol in Editor (Ctrl+Shift+O)"
        )
        if button.toolTip() != tooltip:
            button.setToolTip(tooltip)

    def _populate_symbol_menu(self) -> None:
        menu = getattr(self, "_symbol_menu", None)
        if menu is None:
            return
        menu.clear()
        symbols = self._symbols()
        if not symbols:
            action = menu.addAction("No symbols in this file")
            action.setEnabled(False)
            return
        for name, line, kind in symbols:
            indent = "    " if kind == "method" else ""
            action = menu.addAction(f"{indent}{name}   :{line}")
            action.triggered.connect(lambda _checked=False, ln=int(line): self.symbol_activated.emit(ln))

    def show_symbol_menu(self) -> None:
        button = getattr(self, "_symbol_button", None)
        menu = getattr(self, "_symbol_menu", None)
        if button is not None and menu is not None:
            self._populate_symbol_menu()
            menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _add_symbol_button(self) -> None:
        if self._symbol_button is not None:
            try:
                self._row.removeWidget(self._symbol_button)
            except Exception:
                pass
            self._symbol_button.deleteLater()
            self._symbol_button = None
        sep = QLabel("")
        sep.setFixedSize(10, 10)
        sep_icon = ui_icon("chevron_right", muted_color(), size=10)
        if not sep_icon.isNull():
            sep.setPixmap(sep_icon.pixmap(10, 10))
        self._row.insertWidget(self._row.count() - 1, sep)

        button = QToolButton(self)
        button.setObjectName("breadcrumbSymbol")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        menu.aboutToShow.connect(self._populate_symbol_menu)
        button.setMenu(menu)
        button.clicked.connect(self._populate_symbol_menu)
        self._symbol_menu = menu
        self._symbol_button = button
        self._row.insertWidget(self._row.count() - 1, button)
        self._update_symbol_label()

    def set_path(self, path: str, root: str = "") -> None:
        while self._row.count() > 1:
            item = self._row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._symbol_button = None
        self._symbol_menu = None
        self.setVisible(bool(path))
        if not path:
            return
        segments = self._segments(path, root)
        for index, segment in enumerate(segments):
            if index:
                sep = QLabel("")
                sep.setFixedSize(10, 10)
                sep_icon = ui_icon("chevron_right", muted_color(), size=10)
                if not sep_icon.isNull():
                    sep.setPixmap(sep_icon.pixmap(10, 10))
                self._row.insertWidget(self._row.count() - 1, sep)
            is_file = index == len(segments) - 1
            if is_file:
                file_icon_pm = file_icon(path, 14).pixmap(14, 14)
                if not file_icon_pm.isNull():
                    holder = QWidget()
                    holder_layout = QHBoxLayout(holder)
                    holder_layout.setContentsMargins(0, 0, 0, 0)
                    holder_layout.setSpacing(4)
                    icon_label = QLabel("")
                    icon_label.setPixmap(file_icon_pm)
                    icon_label.setFixedSize(14, 14)
                    holder_layout.addWidget(icon_label)
                    name_label = QLabel(segment)
                    name_label.setObjectName("breadcrumbFile")
                    name_label.setToolTip(path)
                    holder_layout.addWidget(name_label)
                    self._row.insertWidget(self._row.count() - 1, holder)
                    continue
            if is_file:
                label = QLabel(segment)
                label.setObjectName("breadcrumbFile")
                label.setToolTip(path)
                self._row.insertWidget(self._row.count() - 1, label)
                continue
            depth = (len(segments) - 2) - index
            try:
                directory = Path(path).parents[max(0, depth)]
            except (IndexError, ValueError):
                directory = Path(path).parent
            button = QToolButton()
            button.setObjectName("breadcrumbSegment")
            button.setText(segment)
            button.setToolTip(str(directory))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoRaise(True)
            button.clicked.connect(
                lambda _checked=False, d=str(directory): self.directory_clicked.emit(d)
            )
            self._row.insertWidget(self._row.count() - 1, button)
        self._add_symbol_button()
        from aura.ui.motion import fade_in

        fade_in(self, 150)

    @staticmethod
    def _segments(path: str, root: str) -> list[str]:
        target = Path(path)
        rel = None
        if root:
            try:
                rel = target.resolve().relative_to(Path(root).resolve())
            except (OSError, ValueError):
                rel = None
        if rel is not None and rel.parts:
            return list(rel.parts)
        anchor = target.anchor
        parts = [part for part in target.parts if part not in (anchor, "")]
        return parts[-4:] if len(parts) > 4 else parts
