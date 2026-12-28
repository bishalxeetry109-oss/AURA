"""Output and problems panel."""
from __future__ import annotations

from aura.ui.qt import (
    QApplication,
    QEvent,
    QFont,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QSize,
    Qt,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import muted_color
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.file_icons import ui_icon


class OutputPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._channel_lines: dict[str, list[str]] = {}
        self._channel_widgets: dict[str, QPlainTextEdit] = {}

        toolbar = QWidget(self)
        toolbar.setObjectName("outputToolbar")
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(8, 4, 8, 4)
        bar.setSpacing(4)
        self.filter_edit = QLineEdit(toolbar)
        self.filter_edit.setObjectName("outputFilterInput")
        self.filter_edit.setPlaceholderText("Filter output\u2026")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.filter_edit.installEventFilter(self)
        bar.addWidget(self.filter_edit, 1)
        self.wrap_button = self._toolbar_button(toolbar, "Wrap", "Toggle word wrap", self._toggle_wrap, checkable=True)
        bar.addWidget(self.wrap_button)
        self.copy_button = self._toolbar_button(toolbar, "", "Copy output", self._copy_current)
        bar.addWidget(self.copy_button)
        self.clear_button = self._toolbar_button(toolbar, "", "Clear output", self._clear_current)
        bar.addWidget(self.clear_button)
        layout.addWidget(toolbar)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("outputChannels")
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(lambda _i: self._apply_filter())
        layout.addWidget(self.tabs)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(font)
        self.output.setObjectName("outputLog")
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._output_shade = ScrollEdgeShade(self.output)
        self.tabs.addTab(self.output, "Output")
        self._channel_lines["Output"] = []
        self._channel_widgets["Output"] = self.output
        self.empty_state = DepthEmptyState(
            "panel",
            "No output yet",
            "Build logs, command results and agent output will appear here.",
            parent=self.output.viewport(),
        )
        self.output.viewport().installEventFilter(self)
        self._position_output_empty()
        self.empty_state.show()

        self.problems = QTableWidget(0, 4)
        self.problems.setObjectName("flatTable")
        self.problems.setHorizontalHeaderLabels(["Severity", "Message", "File", "Line"])
        self.problems.horizontalHeader().setStretchLastSection(True)
        self.problems.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.problems.setAlternatingRowColors(False)
        self.problems.verticalHeader().setVisible(False)
        self.problems.setShowGrid(False)
        self.tabs.addTab(self.problems, "Problems")

    def _toolbar_button(self, parent: QWidget, text: str, tip: str, handler, checkable: bool = False) -> QToolButton:
        btn = QToolButton(parent)
        btn.setObjectName("outputToolButton")
        btn.setToolTip(tip)
        btn.setAccessibleName(tip)
        btn.setAutoRaise(True)
        btn.setCheckable(checkable)
        btn.setFixedSize(22, 22)
        if text:
            btn.setText(text)
        else:
            icon_name = "trash" if tip == "Clear output" else "copy"
            icon = ui_icon(icon_name, muted_color(), 14)
            if not icon.isNull():
                btn.setIcon(icon)
                btn.setIconSize(QSize(14, 14))
            else:
                btn.setText("x" if icon_name == "trash" else "c")
        btn.clicked.connect(handler)
        return btn

    def _sync_output_empty(self) -> None:
        if not hasattr(self, "empty_state"):
            return
        name = self._current_channel_name() or "Output"
        lines = self._channel_lines.get(name, [])
        filtered = bool(self.filter_edit.text().strip())
        if self.output.toPlainText().strip() and name == "Output":
            self.empty_state.hide()
            return
        if lines and filtered:
            self.empty_state.set_content(
                "No matching output",
                "Try a broader filter or clear it to see all output.",
                "search",
            )
        else:
            self.empty_state.set_content(
                "No output yet",
                "Build logs, command results and agent output will appear here.",
                "panel",
            )
        self._position_output_empty()
        if name == "Output":
            self.empty_state.show()
            self.empty_state.raise_()

    def _position_output_empty(self) -> None:
        if not hasattr(self, "empty_state"):
            return
        viewport = self.output.viewport()
        if viewport.width() <= 0 or viewport.height() <= 0:
            return
        width = max(200, min(340, viewport.width() - 24))
        height = min(176, max(136, viewport.height() - 16))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 10)
        self.empty_state.setGeometry(x, y, width, height)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        output = getattr(self, "output", None)
        if (
            output is not None
            and obj is output.viewport()
            and event.type() == QEvent.Type.Resize
            and hasattr(self, "empty_state")
        ):
            self._position_output_empty()
        filter_edit = getattr(self, "filter_edit", None)
        if (
            filter_edit is not None
            and obj is filter_edit
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
        ):
            if filter_edit.text():
                filter_edit.clear()
            if output is not None:
                output.setFocus()
            return True
        return super().eventFilter(obj, event)

    def log(self, message: str, channel: str = "Output") -> None:
        if channel != "Output":
            self._ensure_channel(channel)
        lines = self._channel_lines.setdefault(channel, [])
        lines.append(message)
        widget = self._channel_widgets.get(channel)
        if widget is None:
            return
        if self.filter_edit.text().strip():
            if self.tabs.currentWidget() is widget:
                self._render_channel(channel)
            return
        widget.appendPlainText(message)
        self._sync_output_empty()

    def _ensure_channel(self, name: str) -> int:
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == name:
                return i
        editor = QPlainTextEdit()
        editor.setReadOnly(True)
        editor.setFont(QFont("JetBrains Mono", 9))
        editor.setObjectName("outputLog")
        if self.wrap_button.isChecked():
            editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.tabs.addTab(editor, name)
        self._channel_lines.setdefault(name, [])
        self._channel_widgets[name] = editor
        return self.tabs.count() - 1

    def _render_channel(self, name: str) -> None:
        widget = self._channel_widgets.get(name)
        if widget is None:
            return
        query = self.filter_edit.text().strip().lower()
        lines = self._channel_lines.get(name, [])
        if query:
            lines = [line for line in lines if query in line.lower()]
        widget.setPlainText("\n".join(lines))
        if name == "Output":
            self._sync_output_empty()

    def _apply_filter(self, _text: str = "") -> None:
        widget = self.tabs.currentWidget()
        if not isinstance(widget, QPlainTextEdit):
            return
        for name, candidate in self._channel_widgets.items():
            if candidate is widget:
                self._render_channel(name)
                return

    def _current_channel_name(self) -> str:
        widget = self.tabs.currentWidget()
        for name, candidate in self._channel_widgets.items():
            if candidate is widget:
                return name
        return ""

    def _copy_current(self) -> None:
        widget = self.tabs.currentWidget()
        if isinstance(widget, QPlainTextEdit):
            QApplication.clipboard().setText(widget.toPlainText())

    def _clear_current(self) -> None:
        name = self._current_channel_name()
        if not name:
            return
        self._channel_lines[name] = []
        widget = self._channel_widgets.get(name)
        if widget is not None:
            widget.clear()
        self._sync_output_empty()

    def _toggle_wrap(self) -> None:
        mode = (
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if self.wrap_button.isChecked()
            else QPlainTextEdit.LineWrapMode.NoWrap
        )
        for widget in self._channel_widgets.values():
            widget.setLineWrapMode(mode)

    def add_problem(self, severity: str, message: str, file: str = "", line: str = "") -> None:
        row = self.problems.rowCount()
        self.problems.insertRow(row)
        self.problems.setItem(row, 0, QTableWidgetItem(severity))
        self.problems.setItem(row, 1, QTableWidgetItem(message))
        self.problems.setItem(row, 2, QTableWidgetItem(file))
        self.problems.setItem(row, 3, QTableWidgetItem(str(line)))

    def clear_problems(self) -> None:
        self.problems.setRowCount(0)
