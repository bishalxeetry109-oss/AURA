"""VS Code-style Debug Console: read-only transcript plus expression input."""
from __future__ import annotations

from aura.ui.qt import (
    QEvent,
    QFont,
    QFrame,
    QHBoxLayout,
    QKeyEvent,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    Qt,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.depth_empty import DepthEmptyState


class DebugConsole(QWidget):
    """Read-only debug transcript with an evaluation input line."""

    evaluate_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("debugConsole")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.output = QPlainTextEdit(self)
        self.output.setObjectName("debugConsoleOutput")
        self.output.setReadOnly(True)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(font)
        layout.addWidget(self.output, 1)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._output_shade = ScrollEdgeShade(self.output)
        self.empty_state = DepthEmptyState(
            "play",
            "Debug console ready",
            "Pause at a breakpoint or evaluate an expression below.",
            parent=self.output.viewport(),
        )
        self.output.viewport().installEventFilter(self)
        self._position_empty_state()
        self.empty_state.show()
        self.empty_state.raise_()

        self.input_row = QFrame(self)
        self.input_row.setObjectName("debugConsoleInputRow")
        input_row = QHBoxLayout(self.input_row)
        input_row.setContentsMargins(10, 4, 6, 4)
        input_row.setSpacing(6)
        self.prompt_label = QLabel("\u203a", self.input_row)
        self.prompt_label.setObjectName("debugConsolePrompt")
        input_row.addWidget(self.prompt_label)
        self.input = QLineEdit(self.input_row)
        self.input.setObjectName("debugConsoleInput")
        self.input.setPlaceholderText("Evaluate expression while paused (Enter to evaluate)")
        self.input.setClearButtonEnabled(True)
        self.input.returnPressed.connect(self._submit)
        self.input.installEventFilter(self)
        input_row.addWidget(self.input, 1)
        self.clear_button = QToolButton(self.input_row)
        self.clear_button.setObjectName("compactButton")
        self.clear_button.setText("Clear")
        self.clear_button.setToolTip("Clear the debug console")
        self.clear_button.setEnabled(False)
        self.clear_button.clicked.connect(self.clear_output)
        input_row.addWidget(self.clear_button)
        layout.addWidget(self.input_row)
        self._history: list[str] = []
        self._history_index = 0

    def _submit(self) -> None:
        expression = self.input.text().strip()
        if not expression:
            return
        if not self._history or self._history[-1] != expression:
            self._history.append(expression)
            if len(self._history) > 100:
                self._history = self._history[-100:]
        self._history_index = len(self._history)
        self.input.clear()
        self.log(f"> {expression}")
        self.evaluate_requested.emit(expression)

    def _history_step(self, delta: int) -> None:
        if not self._history:
            return
        index = max(0, min(len(self._history), self._history_index + int(delta)))
        self._history_index = index
        if index >= len(self._history):
            self.input.clear()
        else:
            self.input.setText(self._history[index])
            self.input.setCursorPosition(len(self.input.text()))

    def _position_empty_state(self) -> None:
        state = getattr(self, "empty_state", None)
        if state is None:
            return
        viewport = self.output.viewport()
        width = max(200, min(360, viewport.width() - 24))
        height = min(176, max(136, viewport.height() - 16))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 12)
        state.setGeometry(x, y, width, height)

    def _sync_empty_state(self) -> None:
        state = getattr(self, "empty_state", None)
        if state is None:
            return
        if self.output.toPlainText().strip():
            state.hide()
            return
        self._position_empty_state()
        state.show()
        state.raise_()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self.output.viewport() and event.type() == QEvent.Type.Resize:
            self._position_empty_state()
        input_edit = getattr(self, "input", None)
        if (
            obj is input_edit
            and input_edit is not None
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
        ):
            if event.key() == Qt.Key.Key_Up:
                self._history_step(-1)
                return True
            if event.key() == Qt.Key.Key_Down:
                self._history_step(1)
                return True
        return super().eventFilter(obj, event)

    def log(self, message: str) -> None:
        text = str(message)
        if text:
            self.output.appendPlainText(text)
            self.clear_button.setEnabled(True)
            self._sync_empty_state()

    def clear_output(self) -> None:
        self.output.clear()
        self.clear_button.setEnabled(False)
        self._sync_empty_state()
