"""Debug session controls for the main window."""
from __future__ import annotations

from pathlib import Path


class MainWindowDebugMixin:
    def _debug_target(self):
        if self.node_debug_session.is_running():
            return self.node_debug_session
        return self.debug_session

    def _set_debug_variables(self, variables: dict | None, line: int | None = None) -> None:
        for group in self._editor_groups():
            for index in range(group.count()):
                editor = group.widget(index)
                setter = getattr(editor, "set_debug_variables", None)
                if callable(setter):
                    setter(variables or {}, line)

    def _debug_continue(self) -> None:
        self._debug_target().continue_()
        self._set_debug_variables({})

    def _debug_step_over(self) -> None:
        self._debug_target().step_over()
        self._set_debug_variables({})

    def _debug_step_into(self) -> None:
        self._debug_target().step_into()
        self._set_debug_variables({})

    def _debug_step_out(self) -> None:
        self._debug_target().step_out()
        self._set_debug_variables({})

    def _start_debugging(self, config: str = "") -> None:
        if isinstance(config, str) and config.startswith("Task: "):
            label = config.removeprefix("Task: ")
            for task in self.tasks_panel.tasks():
                if task.label == label:
                    self._show_panel_tab("Tasks")
                    self.tasks_panel.run_task(task)
                    return
        session = self._debug_target()
        if session.is_running():
            session.continue_()
            return
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a file to run", 3000)
            return
        suffix = Path(editor.path).suffix.lower()
        if suffix in {".py", ".pyw"} and "Node" not in str(config or ""):
            self._start_python_debug(editor.path)
            return
        if suffix in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}:
            self._start_node_debug(editor.path)
            return
        self._run_active_file_in_terminal()
        self.run_debug_panel.set_running(True, f"Running {Path(editor.path).name} in terminal")
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("debug")

    def _launch_debug_session(self, session, path: str) -> None:
        self._last_debug_path = path
        breakpoints = self.run_debug_panel.breakpoints_payload()
        roots = [str(root) for root in self.state.workspace.roots] or [str(Path(path).parent)]
        session.start(path, breakpoints, roots)
        if hasattr(session, "set_pause_on_exceptions"):
            session.set_pause_on_exceptions(self.run_debug_panel.pause_on_exceptions())
        self.run_debug_panel.set_running(True, f"Debugging {Path(path).name}…")
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("debug")
        self.statusBar().showMessage(f"Debugging {Path(path).name}", 3000)

    def _start_python_debug(self, path: str) -> None:
        self._launch_debug_session(self.debug_session, path)

    def _start_node_debug(self, path: str) -> None:
        self._launch_debug_session(self.node_debug_session, path)

    def _restart_debugging(self) -> None:
        path = str(getattr(self, "_last_debug_path", "") or "")
        for session in (self.debug_session, self.node_debug_session):
            if session.is_running():
                session.stop()
        self._set_debug_variables({})
        self.run_debug_panel.set_paused(None)
        self.run_debug_panel.set_running(False)
        if path and Path(path).is_file():
            suffix = Path(path).suffix.lower()
            if suffix in {".py", ".pyw"}:
                self._start_python_debug(path)
                return
            if suffix in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}:
                self._start_node_debug(path)
                return
        self._start_debugging()

    def _on_debug_frame_activated(self, path: str, line: int) -> None:
        if path and Path(path).is_file():
            self.editor_tabs.open_file(path, line=max(1, int(line or 1)))

    def _on_pause_on_exceptions_changed(self, enabled: bool) -> None:
        if self.node_debug_session.is_running():
            self.node_debug_session.set_pause_on_exceptions(bool(enabled))
        state = "on" if enabled else "off"
        self.statusBar().showMessage(f"Pause on uncaught exceptions: {state}", 2500)

    def _stop_debugging(self) -> None:
        session = self._debug_target()
        if session.is_running():
            session.stop()
            self.run_debug_panel.set_running(False)
            self._set_debug_variables({})
            self.statusBar().showMessage("Debugging stopped", 2000)
            return
        if not self.run_debug_panel.is_running() and self.terminal._active is None:
            return
        self.terminal.kill_process()
        self.run_debug_panel.set_running(False)
        self.statusBar().showMessage("Debugging stopped", 2000)

    def _on_debug_stopped(self, payload: dict) -> None:
        self.run_debug_panel.set_paused(payload)
        frames = payload.get("frames") or []
        paused_line = 0
        if frames:
            top = frames[0]
            file_path = str(top.get("file") or "")
            try:
                line = max(1, int(top.get("line") or 1))
            except (TypeError, ValueError):
                line = 1
            paused_line = line
            if file_path and Path(file_path).is_file():
                self.editor_tabs.open_file(file_path, line=line)
        self._set_debug_variables(payload.get("variables") or {}, paused_line)
        reason = str(payload.get("reason") or "paused").title()
        top = frames[0] if frames else {}
        name = Path(str(top.get("file") or "")).name
        self.debug_console.log(f"Paused on {reason} at {name}:{top.get('line', '')}")
        self.statusBar().showMessage(f"Paused on {reason} at {name}:{top.get('line', '')}", 3000)
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("debug")
        session = self._debug_target()
        for expression in self.run_debug_panel.watch_expressions():
            session.evaluate(expression)

    def _on_debug_watch_added(self, expression: str) -> None:
        session = self._debug_target()
        if session.is_running():
            session.evaluate(expression)

    def _on_breakpoint_condition_changed(self, path: str, line: int, condition: str) -> None:
        session = self._debug_target()
        if session.is_running():
            session.set_breakpoints(self.run_debug_panel.breakpoints_payload())

    def _on_breakpoint_enabled_changed(self, path: str, line: int, enabled: bool) -> None:
        try:
            target = str(Path(path).resolve())
        except OSError:
            target = str(path)
        active = self.run_debug_panel.enabled_lines_for(path)
        for group in self._editor_groups():
            for index in range(group.count()):
                editor = group.widget(index)
                editor_path = getattr(editor, "path", None)
                if not editor_path:
                    continue
                try:
                    if str(Path(editor_path).resolve()) != target:
                        continue
                except OSError:
                    continue
                setter = getattr(editor, "set_breakpoints", None)
                if callable(setter):
                    setter(active)
        session = self._debug_target()
        if session.is_running():
            session.set_breakpoints(self.run_debug_panel.breakpoints_payload())

    def _on_debug_console_evaluate(self, expression: str) -> None:
        session = self._debug_target()
        if not session.is_running():
            self.debug_console.log("Start a debug session and pause to evaluate expressions.")
            return
        if session.is_paused():
            session.evaluate(expression)
        else:
            session.write_stdin(expression)

    def _on_debug_evaluated(self, payload: dict) -> None:
        value = str(payload.get("value", ""))
        self.output_panel.log(f"eval → {value}", "Debug Console")
        self.debug_console.log(value if payload.get("ok", True) else f"Error: {value}")
        expression = payload.get("expression")
        if expression:
            self.run_debug_panel.set_watch_result(
                str(expression), value, bool(payload.get("ok", True))
            )

    def _on_debug_output(self, text: str) -> None:
        for line in str(text).splitlines() or [str(text)]:
            self.output_panel.log(line, "Debug Console")
            self.debug_console.log(line)

    def _on_debug_finished(self, code: int) -> None:
        self.run_debug_panel.set_running(False)
        self.run_debug_panel.set_paused(None)
        self._set_debug_variables({})
        message = "Debug session ended" if not code else f"Debug session exited with code {code}"
        self.statusBar().showMessage(message, 3000)
        self.output_panel.log(message, "Debug Console")
        self.debug_console.log(message)

    def _toggle_breakpoint(self) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to toggle a breakpoint", 2000)
            return
        line = editor.editor.textCursor().blockNumber() + 1
        enabled = editor.toggle_breakpoint(line)
        if not editor.path:
            return
        state = "on" if enabled else "off"
        self.statusBar().showMessage(f"Breakpoint {state} at line {line}", 2000)
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("debug")

    def _on_breakpoint_toggled(self, path: str, line: int, enabled: bool) -> None:
        if not path:
            return
        self.run_debug_panel.set_breakpoint(path, line, enabled)
        session = self._debug_target()
        if session.is_running():
            session.set_breakpoints(self.run_debug_panel.breakpoints_payload())

    def _remove_breakpoint(self, path: str, line: int) -> None:
        for tabs in (
            self.editor_tabs,
            getattr(self, "editor_tabs_b", None),
            getattr(self, "editor_tabs_c", None),
            getattr(self, "editor_tabs_d", None),
        ):
            if tabs is None:
                continue
            for i in range(tabs.count()):
                editor = tabs.widget(i)
                if editor is not None and getattr(editor, "path", "") and str(editor.path) == str(path):
                    lines = set(editor.breakpoint_lines())
                    lines.discard(int(line))
                    editor.set_breakpoints(lines)
        session = self._debug_target()
        if session.is_running():
            session.set_breakpoints(self.run_debug_panel.breakpoints_payload())

    def _sync_editor_breakpoints(self, path: str) -> None:
        editor = self._active_editor()
        if editor is None or not editor.path:
            return
        editor.set_breakpoints(self.run_debug_panel.lines_for(str(editor.path)))
