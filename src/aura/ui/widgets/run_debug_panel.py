"""VS Code-style Run and Debug sidebar view."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSize,
    QSizePolicy,
    Qt,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.sidebar_3d import CompactRowDelegate


class _DebugSection(QWidget):
    """Collapsible section with a chevron header and an optional action row."""

    def __init__(
        self,
        title: str,
        body: QWidget,
        *,
        expanded: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("debugSection")
        self._title = title
        self._collapsed = not expanded

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.header_row = QWidget(self)
        self.header_row.setObjectName("debugSectionHeaderRow")
        h = QHBoxLayout(self.header_row)
        h.setContentsMargins(6, 1, 8, 1)
        h.setSpacing(2)
        self.header_button = QToolButton(self.header_row)
        self.header_button.setObjectName("outlineHeader")
        self.header_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_button.setToolTip(f"Toggle {title.title()}")
        self.header_button.clicked.connect(self._toggle)
        h.addWidget(self.header_button)
        h.addStretch(1)
        lay.addWidget(self.header_row)

        self.body = body
        self.body.setVisible(expanded)
        lay.addWidget(self.body)
        self._refresh_header()

    def _toggle(self) -> None:
        self._collapsed = not self._collapsed
        self.body.setVisible(not self._collapsed)
        self._refresh_header()

    def _refresh_header(self) -> None:
        chevron = "\u25b8" if self._collapsed else "\u25be"
        self.header_button.setText(f"{chevron}  {self._title}")


class RunDebugPanel(QWidget):
    """Configuration picker, debug controls and runtime sections."""

    start_requested = Signal(str)
    stop_requested = Signal()
    restart_requested = Signal()
    frame_activated = Signal(str, int)
    continue_requested = Signal()
    step_over_requested = Signal()
    step_into_requested = Signal()
    step_out_requested = Signal()
    pause_on_exceptions_changed = Signal(bool)
    watch_added = Signal(str)
    breakpoint_removed = Signal(str, int)
    breakpoint_enabled_changed = Signal(str, int, bool)
    breakpoint_condition_changed = Signal(str, int, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("runDebugPanel")
        self._running = False
        self._breakpoints: dict[str, set[int]] = {}
        self._disabled_breakpoints: dict[str, set[int]] = {}
        self._breakpoint_conditions: dict[str, dict[int, str]] = {}
        self._watch_expressions: list[str] = []
        self._watch_results: dict[str, str] = {}

        self._build_ui()
        self._refresh_breakpoints()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QWidget(self)
        toolbar.setObjectName("runDebugToolbar")
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(8, 6, 8, 6)
        bar.setSpacing(4)

        self.config_combo = QComboBox(toolbar)
        self.config_combo.setObjectName("runConfigCombo")
        self.config_combo.setToolTip("Run configuration")
        self.config_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.config_combo.setMinimumContentsLength(12)
        self._base_configs = [
            "Run Active File in Terminal",
            "Python: Current File",
            "Node: Current File",
        ]
        self.config_combo.addItems(self._base_configs)
        bar.addWidget(self.config_combo, 1)

        self.start_button = self._control_button(
            toolbar, "play", "Start Debugging (F5)", self._on_start
        )
        bar.addWidget(self.start_button)

        self.stop_button = self._control_button(
            toolbar, "stop", "Stop (Shift+F5)", self._on_stop
        )
        self.stop_button.setEnabled(False)
        bar.addWidget(self.stop_button)

        self.restart_button = self._control_button(
            toolbar, "refresh", "Restart (Ctrl+Shift+F5)", self._on_restart, object_name="debugStepButton"
        )
        self.restart_button.setEnabled(False)
        bar.addWidget(self.restart_button)

        self.pause_on_exceptions_button = self._control_button(
            toolbar,
            "alert",
            "Pause on Exceptions",
            self._on_pause_on_exceptions_toggled,
            object_name="debugStepButton",
        )
        self.pause_on_exceptions_button.setCheckable(True)
        bar.addWidget(self.pause_on_exceptions_button)

        self.continue_button = self._control_button(
            toolbar, "play", "Continue (F5)", self._on_continue, object_name="debugStepButton"
        )
        self.continue_button.setEnabled(False)
        bar.addWidget(self.continue_button)

        self.step_over_button = self._control_button(
            toolbar, "arrow_down", "Step Over (F10)", self._on_step_over, object_name="debugStepButton"
        )
        self.step_over_button.setEnabled(False)
        bar.addWidget(self.step_over_button)

        self.step_into_button = self._control_button(
            toolbar, "chevron_right", "Step Into (F11)", self._on_step_into, object_name="debugStepButton"
        )
        self.step_into_button.setEnabled(False)
        bar.addWidget(self.step_into_button)

        self.step_out_button = self._control_button(
            toolbar, "arrow_up", "Step Out (Shift+F11)", self._on_step_out, object_name="debugStepButton"
        )
        self.step_out_button.setEnabled(False)
        bar.addWidget(self.step_out_button)

        layout.addWidget(toolbar)

        self.status_label = QLabel("No debugging session", self)
        self.status_label.setObjectName("debugStatus")
        layout.addWidget(self.status_label)

        self.breakpoints_list = self._make_list("breakpointsList")
        self.breakpoints_list.itemDoubleClicked.connect(self._on_breakpoint_double_clicked)
        self.breakpoints_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.breakpoints_list.customContextMenuRequested.connect(
            self._on_breakpoint_context_menu
        )
        self.breakpoints_section = _DebugSection(
            "BREAKPOINTS", self.breakpoints_list, parent=self
        )
        layout.addWidget(self.breakpoints_section)

        self.variables_list = self._make_list("variablesList")
        self.variables_list.addItem("Not available until a debugging session is active.")
        self.variables_section = _DebugSection(
            "VARIABLES", self.variables_list, expanded=True, parent=self
        )
        layout.addWidget(self.variables_section)

        watch_body = QWidget(self)
        watch_layout = QVBoxLayout(watch_body)
        watch_layout.setContentsMargins(0, 0, 0, 0)
        watch_layout.setSpacing(0)
        self.watch_input = QLineEdit(watch_body)
        self.watch_input.setObjectName("debugWatchInput")
        self.watch_input.setPlaceholderText("Add expression to watch…")
        self.watch_input.returnPressed.connect(self._on_add_watch)
        watch_layout.addWidget(self.watch_input)
        self.watch_list = self._make_list("watchList")
        self.watch_list.itemDoubleClicked.connect(self._on_watch_double_clicked)
        watch_layout.addWidget(self.watch_list)
        self.watch_section = _DebugSection("WATCH", watch_body, expanded=False, parent=self)
        layout.addWidget(self.watch_section)
        self._refresh_watch()

        self.call_stack_list = self._make_list("callStackList")
        self.call_stack_list.addItem("Call stack appears when paused.")
        self.call_stack_list.itemClicked.connect(self._on_call_stack_clicked)
        self.call_stack_section = _DebugSection(
            "CALL STACK", self.call_stack_list, expanded=False, parent=self
        )
        layout.addWidget(self.call_stack_section)

        layout.addStretch(1)

    def _control_button(
        self, parent: QWidget, icon_name: str, tip: str, handler, object_name: str = ""
    ) -> QToolButton:
        btn = QToolButton(parent)
        btn.setObjectName(
            object_name
            or ("debugStartButton" if icon_name == "play" else "debugStopButton")
        )
        btn.setToolTip(tip)
        btn.setAccessibleName(tip)
        btn.setFixedSize(22, 22)
        btn.setAutoRaise(True)
        btn.setIconSize(QSize(14, 14))
        icon = ui_icon(icon_name, self._muted_color(), 14)
        if icon.isNull():
            btn.setText("\u25b6" if icon_name == "play" else "\u25a0")
        else:
            btn.setIcon(icon)
        btn.clicked.connect(handler)
        return btn

    @staticmethod
    def _muted_color() -> str:
        from aura.ui.theme.tokens import active_tokens

        return str(active_tokens().get("text_muted") or "#8b8e96")

    def _make_list(self, object_name: str) -> QListWidget:
        widget = QListWidget(self)
        widget.setObjectName(object_name)
        widget.setIconSize(QSize(14, 14))
        widget.setMouseTracking(True)
        widget.setItemDelegate(CompactRowDelegate(widget))
        widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        widget.setMaximumHeight(96)
        return widget

    # ------------------------------------------------------------- actions
    def set_task_configs(self, labels: list[str]) -> None:
        """Offer discovered project tasks alongside the built-in run configs."""
        current = self.config_combo.currentText()
        self.config_combo.blockSignals(True)
        self.config_combo.clear()
        self.config_combo.addItems([*self._base_configs, *[f"Task: {label}" for label in labels]])
        index = self.config_combo.findText(current)
        self.config_combo.setCurrentIndex(index if index >= 0 else 0)
        self.config_combo.blockSignals(False)

    def _on_start(self) -> None:
        self.start_requested.emit(self.config_combo.currentText())

    def _on_stop(self) -> None:
        self.stop_requested.emit()

    def _on_continue(self) -> None:
        self.continue_requested.emit()

    def _on_step_over(self) -> None:
        self.step_over_requested.emit()

    def _on_step_into(self) -> None:
        self.step_into_requested.emit()

    def _on_step_out(self) -> None:
        self.step_out_requested.emit()

    def _set_step_buttons(self, enabled: bool) -> None:
        for button in (
            self.continue_button,
            self.step_over_button,
            self.step_into_button,
            self.step_out_button,
        ):
            button.setEnabled(enabled)

    def watch_expressions(self) -> list[str]:
        return list(self._watch_expressions)

    def _on_add_watch(self) -> None:
        text = self.watch_input.text().strip()
        if not text:
            return
        self.watch_input.clear()
        if text in self._watch_expressions:
            return
        self._watch_expressions.append(text)
        self._refresh_watch()
        self.watch_added.emit(text)

    def _on_watch_double_clicked(self, item: QListWidgetItem) -> None:
        expression = item.data(Qt.ItemDataRole.UserRole)
        if not expression:
            return
        self._watch_expressions = [e for e in self._watch_expressions if e != expression]
        self._watch_results.pop(str(expression), None)
        self._refresh_watch()

    def set_watch_result(self, expression: str, value: str, ok: bool = True) -> None:
        self._watch_results[expression] = value if ok else f"⚠ {value}"
        self._refresh_watch()

    def _refresh_watch(self) -> None:
        self.watch_list.clear()
        if not self._watch_expressions:
            placeholder = QListWidgetItem("Add expressions to watch during a session.")
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.watch_list.addItem(placeholder)
            return
        for expression in self._watch_expressions:
            value = self._watch_results.get(expression, "—")
            item = QListWidgetItem(f"{expression} = {value}")
            item.setData(Qt.ItemDataRole.UserRole, expression)
            item.setToolTip("Double-click to remove this watch expression")
            self.watch_list.addItem(item)

    def set_paused(self, payload: dict | None) -> None:
        if not payload:
            self._set_step_buttons(False)
            self.variables_list.clear()
            self.variables_list.addItem("Not available until a debugging session is active.")
            self.call_stack_list.clear()
            self.call_stack_list.addItem("Call stack appears when paused.")
            return
        self._set_step_buttons(True)
        self._watch_results.clear()
        self._refresh_watch()
        variables = payload.get("variables") or {}
        self.variables_list.clear()
        if isinstance(variables, dict) and variables:
            for key in sorted(variables):
                self.variables_list.addItem(f"{key} = {variables[key]}")
        else:
            self.variables_list.addItem("No local variables")
        frames = payload.get("frames") or []
        self.call_stack_list.clear()
        for frame in frames[:8]:
            name = frame.get("name") or "<module>"
            file_name = Path(str(frame.get("file") or "")).name
            item = QListWidgetItem(f"{name}  {file_name}:{frame.get('line', '')}")
            item.setData(
                Qt.ItemDataRole.UserRole,
                {
                    "file": str(frame.get("file") or ""),
                    "line": int(frame.get("line") or 1),
                },
            )
            self.call_stack_list.addItem(item)
        top = frames[0] if frames else {}
        location = f"{Path(str(top.get('file') or '')).name}:{top.get('line', '')}"
        reason = str(payload.get("reason") or "paused").title()
        self.status_label.setText(f"Paused on {reason} at {location}")

    def _on_restart(self) -> None:
        self.restart_requested.emit()

    def _on_pause_on_exceptions_toggled(self, checked: bool = False) -> None:
        self.pause_on_exceptions_changed.emit(bool(checked))

    def pause_on_exceptions(self) -> bool:
        return bool(self.pause_on_exceptions_button.isChecked())

    def _on_call_stack_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, dict) and data.get("file"):
            self.frame_activated.emit(str(data["file"]), int(data.get("line") or 1))

    def set_running(self, running: bool, message: str = "") -> None:
        self._running = running
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.restart_button.setEnabled(running)
        if running:
            self.status_label.setText(message or "Running active file in terminal")
        else:
            self.status_label.setText(message or "No debugging session")
            self.set_paused(None)

    def is_running(self) -> bool:
        return self._running

    # --------------------------------------------------------- breakpoints
    def set_breakpoint(self, path: str, line: int, enabled: bool = True) -> None:
        if not path or line <= 0:
            return
        lines = self._breakpoints.setdefault(path, set())
        if enabled:
            lines.add(int(line))
        else:
            lines.discard(int(line))
            self._breakpoint_conditions.get(path, {}).pop(int(line), None)
            disabled = self._disabled_breakpoints.get(path)
            if disabled is not None:
                disabled.discard(int(line))
                if not disabled:
                    self._disabled_breakpoints.pop(path, None)
            if not lines:
                self._breakpoints.pop(path, None)
                self._disabled_breakpoints.pop(path, None)
        self._refresh_breakpoints()

    def remove_breakpoint(self, path: str, line: int) -> None:
        self.set_breakpoint(path, line, False)
        self.breakpoint_removed.emit(path, int(line))

    def clear_breakpoints(self) -> None:
        self._breakpoints.clear()
        self._disabled_breakpoints.clear()
        self._breakpoint_conditions.clear()
        self._refresh_breakpoints()

    def set_breakpoint_enabled(self, path: str, line: int, enabled: bool = True) -> None:
        if not path or line <= 0 or int(line) not in self._breakpoints.get(path, set()):
            return
        bucket = self._disabled_breakpoints.setdefault(path, set())
        if enabled:
            bucket.discard(int(line))
            if not bucket:
                self._disabled_breakpoints.pop(path, None)
        else:
            bucket.add(int(line))
        self._refresh_breakpoints()
        self.breakpoint_enabled_changed.emit(path, int(line), bool(enabled))

    def is_breakpoint_enabled(self, path: str, line: int) -> bool:
        return int(line) not in self._disabled_breakpoints.get(path, set())

    def enabled_lines_for(self, path: str) -> list[int]:
        disabled = self._disabled_breakpoints.get(path, set())
        return sorted(line for line in self._breakpoints.get(path, set()) if line not in disabled)

    def condition_for(self, path: str, line: int) -> str:
        return self._breakpoint_conditions.get(path, {}).get(int(line), "")

    def set_breakpoint_condition(self, path: str, line: int, condition: str) -> None:
        text = str(condition or "").strip()
        bucket = self._breakpoint_conditions.setdefault(path, {})
        if text:
            bucket[int(line)] = text
        else:
            bucket.pop(int(line), None)
        if not bucket:
            self._breakpoint_conditions.pop(path, None)
        self._refresh_breakpoints()
        self.breakpoint_condition_changed.emit(path, int(line), text)

    def breakpoints_payload(self) -> dict[str, list[dict]]:
        payload: dict[str, list[dict]] = {}
        for path, lines in self._breakpoints.items():
            disabled = self._disabled_breakpoints.get(path, set())
            active = [line for line in sorted(lines) if line not in disabled]
            if active:
                payload[path] = [
                    {"line": int(line), "condition": self.condition_for(path, line)}
                    for line in active
                ]
        return payload

    def breakpoints(self) -> dict[str, list[int]]:
        return {path: sorted(lines) for path, lines in self._breakpoints.items()}

    def lines_for(self, path: str) -> list[int]:
        return sorted(self._breakpoints.get(path, set()))

    def _refresh_breakpoints(self) -> None:
        self.breakpoints_list.clear()
        for path in sorted(self._breakpoints):
            for line in sorted(self._breakpoints[path]):
                name = Path(path).name
                condition = self.condition_for(path, line)
                enabled = line not in self._disabled_breakpoints.get(path, set())
                marker = "\u25cf" if enabled else "\u25cb"
                label = f"{marker}  {name}:{line}"
                if not enabled:
                    label += "  (disabled)"
                if condition:
                    label += f"  if {condition}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, (path, line))
                tooltip = f"{path}:{line}" + (f"\nCondition: {condition}" if condition else "")
                if not enabled:
                    tooltip += "\nDisabled"
                item.setToolTip(tooltip)
                self.breakpoints_list.addItem(item)
        if not self._breakpoints:
            placeholder = QListWidgetItem("No breakpoints")
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.breakpoints_list.addItem(placeholder)

    def _on_breakpoint_double_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and len(data) == 2:
            self.remove_breakpoint(str(data[0]), int(data[1]))

    def _on_breakpoint_context_menu(self, pos) -> None:
        item = self.breakpoints_list.itemAt(pos)
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple) or len(data) != 2:
            return
        path, line = str(data[0]), int(data[1])
        menu = QMenu(self)
        enabled = self.is_breakpoint_enabled(path, line)
        menu.addAction(
            "Disable Breakpoint" if enabled else "Enable Breakpoint",
            lambda: self.set_breakpoint_enabled(path, line, not enabled),
        )
        menu.addAction("Edit Condition…", lambda: self._edit_breakpoint_condition(path, line))
        menu.addAction("Remove Breakpoint", lambda: self.remove_breakpoint(path, line))
        menu.addSeparator()
        menu.addAction("Remove All Breakpoints", self.clear_breakpoints)
        menu.exec(self.breakpoints_list.mapToGlobal(pos))

    def _edit_breakpoint_condition(self, path: str, line: int) -> None:
        current = self.condition_for(path, line)
        text, ok = QInputDialog.getText(
            self,
            "Conditional Breakpoint",
            f"Break only when this expression is true ({Path(path).name}:{line}):",
            text=current,
        )
        if ok:
            self.set_breakpoint_condition(path, line, str(text))
