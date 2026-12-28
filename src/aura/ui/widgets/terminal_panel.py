"""Asynchronous local command console."""
from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable

from aura.core.process_supervisor import ProcessSession, ProcessSupervisor
from aura.ui.qt import (
    QColor,
    QDesktopServices,
    QFont,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QSize,
    QSplitter,
    Qt,
    QTabWidget,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QToolButton,
    QUrl,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.file_icons import ui_icon


class _TerminalSessionWidget(QWidget):
    def __init__(
        self,
        supervisor: ProcessSupervisor | None = None,
        cwd: str | None = None,
        shell: str = "",
        on_output: Callable[[str, str, str], None] | None = None,
        on_finished: Callable[[ProcessSession], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._cwd = cwd or os.getcwd()
        self._tokens: dict = DEFAULT_TOKENS
        self._shell = shell
        self._supervisor = supervisor or ProcessSupervisor()
        self._on_output = on_output
        self._on_finished = on_finished
        self._session_id = ""
        self._commands: list[str] = []
        self._hidden_history: set[str] = set()
        self._command_index = -1
        self._build_ui()
        self.input.installEventFilter(self)
        self.output.installEventFilter(self)
        self.output.viewport().installEventFilter(self)
        self.output.viewport().setMouseTracking(True)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        from aura.ui.qt import Qt

        output = getattr(self, "output", None)
        input_edit = getattr(self, "input", None)
        find_edit = getattr(self, "find_edit", None)
        find_bar = getattr(self, "find_bar", None)
        if output is not None and obj is output.viewport():
            if event.type() == event.Type.Resize:
                self._position_empty_state()
            if event.type() == event.Type.MouseMove:
                url = self.url_at_output_position(event.position().toPoint())
                output.viewport().setCursor(
                    Qt.CursorShape.PointingHandCursor
                    if url and event.modifiers() & Qt.KeyboardModifier.ControlModifier
                    else Qt.CursorShape.IBeamCursor
                )
            if (
                event.type() == event.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier
            ):
                url = self.url_at_output_position(event.position().toPoint())
                if url:
                    QDesktopServices.openUrl(QUrl(url))
                    return True
        if find_edit is not None and obj is find_edit and event.type() == event.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                if find_bar is not None:
                    find_bar.setVisible(False)
                if input_edit is not None:
                    input_edit.setFocus()
                return True
            if (
                event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and event.modifiers() == Qt.KeyboardModifier.ShiftModifier
            ):
                self.find_prev()
                return True
        if obj in (input_edit, output) and event.type() == event.Type.KeyPress:
            if (
                event.key() == Qt.Key.Key_F
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier
            ):
                self.toggle_find()
                return True
        if input_edit is not None and obj is input_edit and event.type() == event.Type.KeyPress:
            if (
                event.key() == Qt.Key.Key_C
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier
            ):
                session = self._supervisor.get(self._session_id)
                if session is not None and session.finished_at is None:
                    self._supervisor.stop(self._session_id)
                    self._append(
                        "\n[Ctrl+C sent to process]\n",
                        self._token("warning", "#F4B544"),
                    )
                    return True
            if (
                event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down)
                and not event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
                and self._commands
            ):
                if event.key() == Qt.Key.Key_Up:
                    if self._command_index == -1:
                        self._command_index = len(self._commands) - 1
                    else:
                        self._command_index = max(0, self._command_index - 1)
                elif self._command_index != -1:
                    self._command_index = min(len(self._commands) - 1, self._command_index + 1)
                else:
                    return True
                input_edit.setText(self._commands[self._command_index])
                return True
        return super().eventFilter(obj, event)

    def url_at_output_position(self, pos) -> str | None:
        cursor = self.output.cursorForPosition(pos)
        text = cursor.block().text()
        column = cursor.positionInBlock()
        for match in re.finditer(r"https?://[^\s)\]}>'\"<]+", text):
            start, end = match.span()
            if start <= column <= max(start, end - 1):
                return match.group(0).rstrip(".,;:")
        return None

    def _token(self, key: str, fallback: str) -> str:
        return str((self._tokens or DEFAULT_TOKENS).get(key, fallback))

    def set_preferences(self, shell: str, font_family: str, font_size: int) -> None:
        self._shell = shell.strip()
        font = QFont(font_family, font_size)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(font)
        self.input.setFont(font)

    def apply_theme(self, tokens: dict) -> None:
        """Refresh theme-dependent styling for the terminal surfaces."""
        self._tokens = tokens
        self._style_polish(self.prompt_label)
        empty_state = getattr(self, "empty_state", None)
        if empty_state is not None:
            empty_state.set_tokens(tokens)

    def _style_polish(self, widget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Output area ───────────────────────────────────────────────
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        font = QFont("JetBrains Mono", 10)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(font)
        self.output.setObjectName("terminalOutput")
        layout.addWidget(self.output, 1)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._output_shade = ScrollEdgeShade(self.output)
        self.empty_state = DepthEmptyState(
            "terminal",
            "Terminal ready",
            "Run a command below. Ctrl+` toggles the panel · ↑ recalls history.",
            tokens=self._tokens,
            parent=self.output.viewport(),
        )
        self._position_empty_state()
        self.empty_state.show()
        self.empty_state.raise_()

        self.find_bar = QWidget()
        self.find_bar.setObjectName("terminalFindBar")
        find_layout = QHBoxLayout(self.find_bar)
        find_layout.setContentsMargins(8, 4, 8, 4)
        find_layout.setSpacing(4)
        self.find_edit = QLineEdit()
        self.find_edit.setObjectName("terminalFindInput")
        self.find_edit.setPlaceholderText("Find in terminal…")
        self.find_edit.setMaximumWidth(260)
        self.find_edit.returnPressed.connect(self.find_next)
        self.find_edit.textChanged.connect(self._refresh_find_count)
        self.find_edit.installEventFilter(self)
        find_layout.addWidget(self.find_edit)
        self.find_count_label = QLabel("0 matches")
        self.find_count_label.setObjectName("mutedLabel")
        find_layout.addWidget(self.find_count_label)
        find_layout.addStretch(1)
        self.find_prev_button = QToolButton()
        self.find_prev_button.setObjectName("compactButton")
        self.find_prev_button.setText("Prev")
        self.find_prev_button.clicked.connect(self.find_prev)
        find_layout.addWidget(self.find_prev_button)
        self.find_next_button = QToolButton()
        self.find_next_button.setObjectName("compactButton")
        self.find_next_button.setText("Next")
        self.find_next_button.clicked.connect(self.find_next)
        find_layout.addWidget(self.find_next_button)
        self.find_close_button = QToolButton()
        self.find_close_button.setObjectName("compactButton")
        self.find_close_button.setText("Close")
        self.find_close_button.clicked.connect(lambda: self.find_bar.setVisible(False))
        find_layout.addWidget(self.find_close_button)
        self.find_bar.setVisible(False)
        layout.addWidget(self.find_bar)

        # ── Prompt row (VS Code-style terminal prompt) ─────────────────
        input_row = QWidget()
        input_row.setObjectName("terminalInputRow")
        input_wrapper = QHBoxLayout(input_row)
        input_wrapper.setContentsMargins(12, 3, 12, 6)
        input_wrapper.setSpacing(6)
        self.prompt_label = QLabel("❯")
        self.prompt_label.setObjectName("terminalPrompt")
        input_wrapper.addWidget(self.prompt_label)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Enter command…")
        self.input.returnPressed.connect(self._run_command)
        self.input.setFont(font)
        self.input.setObjectName("terminalInput")
        self.input.textEdited.connect(lambda _text: setattr(self, "_command_index", -1))
        input_wrapper.addWidget(self.input, 1)
        self.cwd_label = QLabel("")
        self.cwd_label.setObjectName("terminalCwd")
        self.cwd_label.setMaximumWidth(180)
        self._set_cwd_label(self._cwd)
        input_wrapper.addWidget(self.cwd_label)
        self.history_button = QToolButton()
        self.history_button.setObjectName("terminalHistoryButton")
        self.history_button.setToolTip("Command history")
        self.history_button.setAccessibleName("Command history")
        self.history_button.setCursor(Qt.CursorShape.PointingHandCursor)
        history_icon = ui_icon("chevron_down", self._token("text_faint", "#687487"), size=12)
        if not history_icon.isNull():
            self.history_button.setIcon(history_icon)
        self.history_button.setIconSize(QSize(12, 12))
        self.history_menu = QMenu(self.history_button)
        self.history_menu.aboutToShow.connect(self._populate_history_menu)
        self.history_button.setMenu(self.history_menu)
        self.history_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        input_wrapper.addWidget(self.history_button)
        layout.addWidget(input_row)

    def toggle_find(self) -> None:
        visible = self.find_bar.isHidden()
        self.find_bar.setVisible(visible)
        if visible:
            self.find_edit.setFocus()
            self.find_edit.selectAll()
            self._refresh_find_count()

    def _refresh_find_count(self, *_args) -> None:
        needle = self.find_edit.text().strip()
        if not needle:
            self.find_count_label.setText("0 matches")
            return
        count = self.output.toPlainText().lower().count(needle.lower())
        self.find_count_label.setText(f"{count} match{'es' if count != 1 else ''}")

    def _find(self, backwards: bool) -> None:
        needle = self.find_edit.text().strip()
        if not needle:
            return
        flags = QTextDocument.FindFlag.FindBackward if backwards else QTextDocument.FindFlag(0)
        if not self.output.find(needle, flags):
            cursor = self.output.textCursor()
            cursor.movePosition(
                QTextCursor.MoveOperation.End if backwards else QTextCursor.MoveOperation.Start
            )
            self.output.setTextCursor(cursor)
            self.output.find(needle, flags)

    def find_next(self) -> None:
        self._find(False)

    def find_prev(self) -> None:
        self._find(True)

    def _set_cwd_label(self, path: str) -> None:
        label = getattr(self, "cwd_label", None)
        if label is None:
            return
        label.setToolTip(path)
        short = path if len(path) <= 30 else "…" + path[-29:]
        label.setText(short)

    def set_cwd(self, path: str) -> None:
        self._cwd = path
        self._set_cwd_label(path)
        self._append(f"[cwd] {path}\n", self._token("text_faint", "#687487"))

    def _populate_history_menu(self) -> None:
        menu = getattr(self, "history_menu", None)
        if menu is None:
            return
        menu.clear()
        seen: list[str] = []
        for item in self.command_history():
            command = str(item.get("command") or "").strip()
            if command and command not in seen and command not in self._hidden_history:
                seen.append(command)
        for command in reversed(self._commands):
            if command not in seen:
                seen.append(command)
        if not seen:
            empty = menu.addAction("No commands yet")
            empty.setEnabled(False)
            return
        for command in seen[:12]:
            label = command if len(command) <= 56 else command[:53] + "…"
            menu.addAction(label, lambda c=command: self._recall_command(c))
        menu.addSeparator()
        menu.addAction("Clear history", self._clear_history)

    def _recall_command(self, command: str) -> None:
        self.input.setText(command)
        self.input.setFocus()
        self.input.setCursorPosition(len(command))

    def _clear_history(self) -> None:
        for item in self.command_history():
            command = str(item.get("command") or "").strip()
            if command:
                self._hidden_history.add(command)
        self._hidden_history.update(self._commands)
        self._commands.clear()
        self._command_index = -1

    def _run_command(self) -> None:
        cmd = self.input.text().strip()
        if not cmd:
            return
        self._execute(cmd)

    def run_text(self, command: str) -> bool:
        """Run a command string directly (used by Run Selected Text)."""
        text = (command or "").strip()
        if not text:
            return False
        self._execute(text)
        return True

    def _execute(self, cmd: str) -> None:
        active = self._supervisor.get(self._session_id)
        if active is not None and active.finished_at is None:
            # A process is running: send the text to its stdin instead of
            # starting a new command.
            self._supervisor.write_input(self._session_id, cmd + "\n")
            self.input.clear()
            self._append(f"> {cmd}\n", self._token("accent_soft", "#5798FF"))
            return
        self.input.clear()
        self._append(f"> {cmd}\n", self._token("accent_soft", "#5798FF"))
        self._hidden_history.discard(cmd)
        self._commands.append(cmd)
        self._command_index = -1
        if cmd.lower().startswith("cd "):
            self._handle_cd(cmd[3:].strip())
            return
        session = self._supervisor.start(
            cmd,
            cwd=self._cwd,
            title=f"Terminal {len(self._supervisor.list()) + 1}",
            timeout=120,
            scope="terminal",
            shell=self._default_shell(),
            on_output=self._on_output,
            on_finished=self._on_finished,
        )
        self._session_id = session.id

    def command_history(self, limit: int = 50) -> list[dict[str, object]]:
        history = [
            item
            for item in self._supervisor.history(limit * 4)
            if item.get("scope") == "terminal" and item.get("cwd") == self._cwd
        ]
        return history[:limit]

    def _default_shell(self) -> str:
        if self._shell:
            return self._shell
        if os.name == "nt":
            return os.environ.get("COMSPEC", "powershell.exe")
        return os.environ.get("SHELL", "/bin/sh")

    def _handle_cd(self, arg: str) -> None:
        target = arg.strip('"').strip("'")
        if not target:
            target = os.path.expanduser("~")
        new_path = os.path.abspath(os.path.join(self._cwd, target))
        if os.path.isdir(new_path):
            self._cwd = new_path
            self._set_cwd_label(self._cwd)
            self._append(f"[cwd] {self._cwd}\n", self._token("text_faint", "#687487"))
        else:
            self._append(f"Directory not found: {target}\n", self._token("error", "#F06464"))

    def _sync_empty_state(self) -> None:
        state = getattr(self, "empty_state", None)
        if state is None:
            return
        content = [
            line
            for line in self.output.toPlainText().splitlines()
            if line.strip() and not line.strip().startswith("[cwd]")
        ]
        if content:
            state.hide()
            return
        self._position_empty_state()
        state.show()
        state.raise_()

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

    def _append(self, text: str, color: str | None = None) -> None:
        if color is None:
            color = self._token("terminal_fg", "#E7EAF0")
        cursor = self.output.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        char_fmt = QTextCharFormat()
        char_fmt.setForeground(QColor(color))
        cursor.insertText(text, char_fmt)
        self.output.setTextCursor(cursor)
        self.output.ensureCursorVisible()
        self._sync_empty_state()
        if getattr(self, "find_bar", None) is not None and not self.find_bar.isHidden():
            self._refresh_find_count()

    def kill_process(self) -> None:
        if self._session_id and self._supervisor.stop(self._session_id):
            self._append("\n[process killed]\n", self._token("warning", "#F4B544"))

    def _on_supervisor_output(self, session_id: str, stream: str, text: str) -> None:
        if session_id == self._session_id:
            err_color = self._token("error", "#F06464") if stream == "stderr" else None
            self._append(text, err_color)

    def _on_supervisor_finished(self, session: ProcessSession) -> None:
        if session.id != self._session_id:
            return
        reason = "timed out" if session.timed_out else "cancelled" if session.cancelled else f"exit {session.exit_code}"
        self._append(f"\n[{reason}]\n", self._token("text_faint", "#687487"))


class TerminalPanel(QWidget):
    """Tabbed command-console workspace sharing the app process supervisor."""

    output_received = Signal(str, str, str)
    process_finished = Signal(object)

    def __init__(
        self,
        supervisor: ProcessSupervisor | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._supervisor = supervisor or ProcessSupervisor()
        self._cwd = os.getcwd()
        self._shell = ""
        self._custom_profiles: list[tuple[str, str]] = []
        self._profile_menus: list[tuple[QMenu, QWidget]] = []
        self._font_family = "JetBrains Mono"
        self._font_size = 10
        self._tokens: dict | None = DEFAULT_TOKENS
        self.output_received.connect(self._on_supervisor_output)
        self.process_finished.connect(self._on_supervisor_finished)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._split_visible = False
        self._active_group = "a"
        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter.setObjectName("terminalSplitter")
        self._splitter.setChildrenCollapsible(False)

        self.tabs = self._make_tab_widget("terminalTabs")
        self.tabs.tabCloseRequested.connect(lambda index: self._close_in(self.tabs, index))
        self.tabs.setCornerWidget(self._build_tab_corner(self.tabs), Qt.Corner.TopRightCorner)
        self.tabs.currentChanged.connect(lambda _i: self._set_active_group("a"))
        self._splitter.addWidget(self.tabs)

        self.tabs_b = self._make_tab_widget("terminalTabsB")
        self.tabs_b.tabCloseRequested.connect(lambda index: self._close_in(self.tabs_b, index))
        self.tabs_b.currentChanged.connect(lambda _i: self._set_active_group("b"))
        self.tabs_b.hide()
        self._splitter.addWidget(self.tabs_b)

        layout.addWidget(self._splitter, 1)
        self.new_terminal(target=self.tabs)

    def set_motion_enabled(self, enabled: bool) -> None:
        for widget in (self.tabs, self.tabs_b):
            bar = widget.tabBar()
            if hasattr(bar, "set_motion_enabled"):
                bar.set_motion_enabled(enabled)

    def _make_tab_widget(self, object_name: str) -> QTabWidget:
        from aura.ui.widgets.editor_tabs import _DepthTabBar

        tabs = QTabWidget()
        tabs.setObjectName(object_name)
        tabs.setTabBar(_DepthTabBar(tabs))
        tabs.setDocumentMode(True)
        tabs.setTabsClosable(True)
        tabs.setMovable(True)
        tabs.tabBar().setIconSize(QSize(14, 14))
        tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tabs.tabBar().customContextMenuRequested.connect(
            lambda pos, widget=tabs: self._show_tab_context_menu(widget, pos)
        )
        return tabs

    def _show_tab_context_menu(self, tabs: QTabWidget, pos) -> None:
        index = tabs.tabBar().tabAt(pos)
        if index < 0:
            return
        menu = QMenu(self)
        menu.addAction("Rename Tab…", lambda: self._rename_tab(tabs, index))
        menu.addAction("Close Others", lambda: self._close_others_in(tabs, index))
        menu.addAction("Close", lambda: self._close_in(tabs, index))
        menu.exec(tabs.tabBar().mapToGlobal(pos))

    def _rename_tab(self, tabs: QTabWidget, index: int) -> None:
        current = tabs.tabText(index)
        name, ok = QInputDialog.getText(self, "Rename Terminal", "Terminal name:", text=current)
        if ok and name.strip():
            tabs.setTabText(index, name.strip())

    def _close_others_in(self, tabs: QTabWidget, index: int) -> None:
        for i in reversed(range(tabs.count())):
            if i != index:
                self._close_in(tabs, i)

    def _set_active_group(self, group: str) -> None:
        if group == "b" and not self._split_visible:
            return
        self._active_group = group

    def _active_tabs(self) -> QTabWidget:
        if self._split_visible and self._active_group == "b":
            return self.tabs_b
        return self.tabs

    def _build_tab_corner(self, owner: QTabWidget) -> QWidget:
        """VS Code-style terminal actions aligned to the right of the tab bar."""
        corner = QWidget()
        corner.setObjectName("terminalTabCorner")
        h = QHBoxLayout(corner)
        h.setContentsMargins(4, 0, 6, 0)
        h.setSpacing(2)
        self._corner_tool_buttons: list[tuple[QToolButton, str]] = []

        def add_tool(icon_name: str, tip: str, handler) -> QToolButton:
            btn = QToolButton(corner)
            btn.setObjectName("terminalToolButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setAutoRaise(True)
            btn.setFixedSize(22, 22)
            btn.setIconSize(QSize(14, 14))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            color = str((self._tokens or DEFAULT_TOKENS).get("text_muted") or "#8b8e96")
            icon = ui_icon(icon_name, color, 14)
            if icon.isNull():
                btn.setText(icon_name[:1])
            else:
                btn.setIcon(icon)
                self._corner_tool_buttons.append((btn, icon_name))
            btn.clicked.connect(lambda _checked=False: handler())
            h.addWidget(btn)
            return btn

        self.new_tool_button = add_tool("plus", "New terminal", lambda: self.new_terminal(target=owner))
        self.new_tool_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self._new_terminal_menu = QMenu(self.new_tool_button)
        self._populate_profile_menu(self._new_terminal_menu, owner)
        self._profile_menus.append((self._new_terminal_menu, owner))
        self.new_tool_button.setMenu(self._new_terminal_menu)
        self.clear_tool_button = add_tool(
            "trash", "Clear terminal", lambda: self._clear_in(owner)
        )
        self.stop_tool_button = add_tool(
            "stop", "Kill running process", lambda: self._kill_in(owner)
        )
        self.split_tool_button = add_tool("split", "Split terminal", self.toggle_split)
        return corner

    def _clear_in(self, tabs: QTabWidget) -> None:
        widget = tabs.currentWidget()
        if isinstance(widget, _TerminalSessionWidget):
            widget.output.clear()

    def _kill_in(self, tabs: QTabWidget) -> None:
        widget = tabs.currentWidget()
        if isinstance(widget, _TerminalSessionWidget):
            widget.kill_process()

    def run_in_active(self, command: str) -> bool:
        """Run a command in the active terminal, creating one if needed."""
        session = self._active
        if session is None:
            self.new_terminal()
            session = self._active
        if session is None:
            return False
        return session.run_text(command)

    def clear_current(self) -> None:
        self._clear_in(self._active_tabs())

    def toggle_split(self) -> None:
        """Split the terminal area into two side-by-side groups (VS Code)."""
        if not self._split_visible:
            self._split_visible = True
            self.tabs_b.show()
            if self.tabs_b.count() == 0:
                self.new_terminal(target=self.tabs_b)
            total = max(self._splitter.width(), 400)
            half = total // 2
            self._splitter.setSizes([half, total - half])
            self._active_group = "b"
            self.split_tool_button.setToolTip("Unsplit terminal")
            return
        self._split_visible = False
        self._active_group = "a"
        for index in reversed(range(self.tabs_b.count())):
            session = self.tabs_b.widget(index)
            if isinstance(session, _TerminalSessionWidget):
                session.kill_process()
            self.tabs_b.removeTab(index)
            session.deleteLater()
        self.tabs_b.hide()
        self.split_tool_button.setToolTip("Split terminal")

    @property
    def _active(self) -> _TerminalSessionWidget | None:
        widget = self._active_tabs().currentWidget()
        return widget if isinstance(widget, _TerminalSessionWidget) else None

    @property
    def _cwd(self) -> str:
        active = self._active
        return active._cwd if active is not None else self.__cwd

    @_cwd.setter
    def _cwd(self, value: str) -> None:
        self.__cwd = value

    def _populate_profile_menu(self, menu: QMenu, owner: QWidget) -> None:
        menu.clear()
        for label, shell in self.available_profiles():
            action = menu.addAction(label)
            action.triggered.connect(
                lambda _checked=False, s=shell, o=owner: self.new_terminal(target=o, shell=s)
            )

    def _rebuild_profile_menus(self) -> None:
        for menu, owner in self._profile_menus:
            self._populate_profile_menu(menu, owner)

    def available_profiles(self) -> list[tuple[str, str]]:
        """Terminal profiles offered by the New Terminal dropdown (VS Code)."""
        configured = self._shell.strip()
        profiles: list[tuple[str, str]] = []
        seen_labels: set[str] = set()
        for label, shell in self._custom_profiles:
            if label and shell and label not in seen_labels:
                profiles.append((label, shell))
                seen_labels.add(label)
        if os.name == "nt":
            if "PowerShell" not in seen_labels:
                profiles.append(("PowerShell", configured or "powershell.exe"))
                seen_labels.add("PowerShell")
            if shutil.which("cmd.exe") or shutil.which("cmd"):
                profiles.append(("Command Prompt", "cmd.exe"))
            if shutil.which("pwsh"):
                profiles.append(("PowerShell 7", "pwsh.exe"))
            for candidate in (
                r"C:\Program Files\Git\bin\bash.exe",
                r"C:\Program Files\Git\usr\bin\bash.exe",
            ):
                if os.path.exists(candidate):
                    profiles.append(("Git Bash", candidate))
                    break
        else:
            if "Default" not in seen_labels:
                profiles.append(("Default", configured or os.environ.get("SHELL", "/bin/sh")))
                seen_labels.add("Default")
            seen = {shell for _label, shell in profiles}
            for name in ("bash", "zsh", "fish"):
                path = shutil.which(name)
                if path and path not in seen:
                    profiles.append((name.capitalize(), path))
                    seen.add(path)
        return profiles

    def new_terminal(self, target: QTabWidget | None = None, shell: str | None = None) -> None:
        tabs = target if target is not None else self._active_tabs()
        chosen_shell = self._shell if shell is None else shell
        session = _TerminalSessionWidget(
            self._supervisor,
            cwd=self._cwd,
            shell=chosen_shell,
            on_output=self.output_received.emit,
            on_finished=self.process_finished.emit,
            parent=self,
        )
        if self._tokens is not None:
            session.apply_theme(self._tokens)
        session.set_preferences(chosen_shell, self._font_family, self._font_size)
        index = tabs.addTab(session, f"Terminal {tabs.count() + 1}")
        color = str((self._tokens or DEFAULT_TOKENS).get("text_muted") or "#8b8e96")
        tabs.setTabIcon(index, ui_icon("terminal", color, 16))
        tabs.setTabToolTip(index, self._cwd)
        tabs.setCurrentIndex(index)

    def close_current(self) -> None:
        tabs = self._active_tabs()
        index = tabs.currentIndex()
        if index >= 0:
            self._close_in(tabs, index)

    def close_tab(self, index: int) -> None:
        self._close_in(self.tabs, index)

    def _close_in(self, tabs: QTabWidget, index: int) -> None:
        session = tabs.widget(index)
        if not isinstance(session, _TerminalSessionWidget):
            return
        bar = tabs.tabBar()
        if hasattr(bar, "play_tab_close") and 0 <= index < bar.count():
            bar.play_tab_close(bar.tabRect(index))
        session.kill_process()
        tabs.removeTab(index)
        session.deleteLater()
        if tabs is self.tabs_b:
            if tabs.count() == 0 and self._split_visible:
                self._split_visible = False
                self._active_group = "a"
                tabs.hide()
                if hasattr(self, "split_tool_button"):
                    self.split_tool_button.setToolTip("Split terminal")
            return
        if tabs.count() == 0:
            self.new_terminal(target=tabs)

    def set_cwd(self, path: str) -> None:
        self.__cwd = path
        if self._active is not None:
            self._active.set_cwd(path)
        index = self.tabs.currentIndex()
        if index >= 0:
            self.tabs.setTabToolTip(index, path)

    def set_preferences(
        self,
        shell: str,
        font_family: str,
        font_size: int,
        profiles: list[dict[str, str]] | None = None,
    ) -> None:
        self._shell = shell.strip()
        self._font_family = font_family
        self._font_size = font_size
        if profiles is not None:
            parsed: list[tuple[str, str]] = []
            for entry in profiles:
                if isinstance(entry, dict):
                    label = str(entry.get("name") or entry.get("label") or "").strip()
                    command = str(entry.get("command") or entry.get("shell") or "").strip()
                else:
                    label, command = "", ""
                if label and command:
                    parsed.append((label, command))
            self._custom_profiles = parsed
            self._rebuild_profile_menus()
        for tabs in (self.tabs, self.tabs_b):
            for index in range(tabs.count()):
                session = tabs.widget(index)
                if isinstance(session, _TerminalSessionWidget):
                    session.set_preferences(shell, font_family, font_size)

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        for tabs in (self.tabs, self.tabs_b):
            for index in range(tabs.count()):
                session = tabs.widget(index)
                if isinstance(session, _TerminalSessionWidget):
                    session.apply_theme(tokens)
        color = str(tokens.get("text_muted") or "#8b8e96")
        for button, icon_name in getattr(self, "_corner_tool_buttons", []):
            icon = ui_icon(icon_name, color, 14)
            if not icon.isNull():
                button.setIcon(icon)

    def _default_shell(self) -> str:
        if self._active is not None:
            return self._active._default_shell()
        if self._shell:
            return self._shell
        return os.environ.get("COMSPEC", "powershell.exe") if os.name == "nt" else os.environ.get("SHELL", "/bin/sh")

    def kill_process(self) -> None:
        if self._active is not None:
            self._active.kill_process()

    def command_history(self, limit: int = 50) -> list[dict[str, object]]:
        return self._active.command_history(limit) if self._active is not None else []

    def _on_supervisor_output(self, session_id: str, stream: str, text: str) -> None:
        for tabs in (self.tabs, self.tabs_b):
            for index in range(tabs.count()):
                session = tabs.widget(index)
                if isinstance(session, _TerminalSessionWidget):
                    session._on_supervisor_output(session_id, stream, text)

    def _on_supervisor_finished(self, process_session: ProcessSession) -> None:
        for tabs in (self.tabs, self.tabs_b):
            for index in range(tabs.count()):
                session = tabs.widget(index)
                if isinstance(session, _TerminalSessionWidget):
                    session._on_supervisor_finished(process_session)
