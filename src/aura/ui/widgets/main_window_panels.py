"""Diagnostics, panel and terminal behavior for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import Qt
from aura.ui.widgets.explorer_panel import TAB_SEARCH
from aura.ui.widgets.problems_panel import pick_next_problem


class MainWindowPanelsMixin:
    def _collect_diagnostics_rows(self, limit: int = 200) -> list[dict]:
        rows: list[dict] = []
        seen: set[tuple] = set()

        def _add(row: dict) -> None:
            key = (row.get("path"), row.get("line"), row.get("message"))
            if key not in seen:
                seen.add(key)
                rows.append(row)

        try:
            for row in self.workspace_service.diagnostics(limit=limit):
                _add(row)
        except Exception:
            pass
        try:
            for group in self._editor_groups():
                for row in group.workspace_diagnostics(limit=limit):
                    _add(row)
        except Exception:
            pass
        rows.sort(key=lambda r: (r.get("severity", 1) != 1, str(r.get("path")), r.get("line", 0)))
        return rows[:limit]

    def _on_task_problems(self, rows: list) -> None:
        """Merge parsed test/build failures into the Problems panel."""
        self._task_problems = [row for row in (rows or []) if isinstance(row, dict)]
        self._refresh_problems()

    def _refresh_problems(self) -> None:
        """Populate the Problems panel and status-bar counters."""
        panel = getattr(self, "problems_panel", None)
        rows = self._collect_diagnostics_rows() + list(getattr(self, "_task_problems", []))
        errors = sum(1 for row in rows if int(row.get("severity", 1) or 1) == 1)
        warnings = sum(1 for row in rows if int(row.get("severity", 1) or 1) == 2)
        if panel is not None:
            panel.set_problems(rows)
            tabs = getattr(self, "_panel_tabs", None)
            if tabs is not None:
                for index in range(tabs.count()):
                    if tabs.tabText(index).startswith("Problems"):
                        tabs.setTabText(index, f"Problems {len(rows)}" if rows else "Problems")
                        break
        label = getattr(self, "problems_label", None)
        if label is not None:
            label.setText(f"\u2297 {errors}  \u26a0 {warnings}")
            label.setToolTip(
                f"{errors} error{'s' if errors != 1 else ''}, "
                f"{warnings} warning{'s' if warnings != 1 else ''} — click to open Problems"
            )
        self._push_minimap_markers(rows)

    def _push_minimap_markers(self, rows: list[dict]) -> None:
        """Group Problems rows by file and paint them on each editor."""
        grouped: dict[str, list[tuple[int, int]]] = {}
        rich: dict[str, list[dict]] = {}
        for row in rows:
            path = row.get("path")
            if not path:
                continue
            try:
                key = str(Path(str(path)).resolve()).lower()
            except OSError:
                key = str(path).lower()
            grouped.setdefault(key, []).append(
                (int(row.get("line", 1) or 1), int(row.get("severity", 1) or 1))
            )
            rich.setdefault(key, []).append(dict(row))
        for group in self._editor_groups():
            for index in range(group.count()):
                widget = group.widget(index)
                setter = getattr(widget, "set_diagnostic_markers", None)
                rich_setter = getattr(widget, "set_diagnostics", None)
                if setter is None and rich_setter is None:
                    continue
                path = getattr(widget, "path", None)
                if not path:
                    if setter is not None:
                        setter([])
                    if rich_setter is not None:
                        rich_setter([])
                    continue
                try:
                    key = str(Path(str(path)).resolve()).lower()
                except OSError:
                    key = str(path).lower()
                if setter is not None:
                    setter(grouped.get(key, []))
                if rich_setter is not None:
                    rich_setter(rich.get(key, []))

    def _show_problem(self, path: str, line: int) -> None:
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.editor_tabs.open_file(path, line)

    def _find_selection_in_files(self) -> None:
        editor = self._active_editor()
        selected = ""
        if editor is not None and hasattr(editor, "editor"):
            cursor = editor.editor.textCursor()
            if cursor.hasSelection():
                selected = cursor.selectedText().replace("\u2029", "\n")
        self._focus_explorer_tab(TAB_SEARCH)
        if selected:
            self.search_panel.query_edit.setText(selected)

    def _replace_in_files(self) -> None:
        """Open workspace search with the replace row visible (Ctrl+Shift+H)."""
        self._find_selection_in_files()
        panel = getattr(self, "search_panel", None)
        toggle = getattr(panel, "replace_toggle", None)
        if toggle is not None and not toggle.isChecked():
            toggle.setChecked(True)

    def _focus_diagnostics(self) -> None:
        """Expose the latest Problems rows and show the panel."""
        self._refresh_problems()
        self._show_panel_tab("Problems")

    def _navigate_problem(self, step: int) -> None:
        rows = self._collect_diagnostics_rows()
        if not rows:
            self.statusBar().showMessage("No problems found", 2000)
            return
        editor = self._active_editor()
        current_path = getattr(editor, "path", "") if editor is not None else ""
        current_line = 1
        if editor is not None and hasattr(editor, "get_cursor_position"):
            try:
                current_line = int(editor.get_cursor_position().get("line", 1) or 1)
            except Exception:
                current_line = 1
        row = pick_next_problem(rows, current_path, current_line, step)
        if row is not None and row.get("path"):
            self._show_problem(str(row.get("path")), int(row.get("line", 1) or 1))

    def _restore_panel_view(self) -> None:
        """Restore the bottom panel's last selected tab (safe on unknown names)."""
        tabs = getattr(self, "_panel_tabs", None)
        if tabs is None:
            return
        wanted = str(getattr(self.state.config_service.config.sidebar, "panel_view", "") or "")
        if not wanted:
            return
        for index in range(tabs.count()):
            if tabs.tabText(index) == wanted:
                tabs.setCurrentIndex(index)
                return

    def _show_panel_tab(self, title: str) -> None:
        dock = getattr(self, "terminal_dock", None)
        tabs = getattr(self, "_panel_tabs", None)
        if dock is None or tabs is None:
            return
        for index in range(tabs.count()):
            if tabs.tabText(index).startswith(title):
                tabs.setCurrentIndex(index)
                break
        was_visible = dock.isVisible()
        dock.setVisible(True)
        dock.raise_()
        if not was_visible:
            self._animate_panel_reveal()
        self._sync_dock_rail()

    def _toggle_panel(self) -> None:
        """Toggle the bottom panel (VS Code Ctrl+J)."""
        self._toggle_dock_panel()

    def _toggle_terminal_split(self) -> None:
        """Show the terminal and toggle its split layout (VS Code)."""
        self._show_panel_tab("Terminal")
        self.terminal.toggle_split()

    def _new_terminal(self) -> None:
        """Always open a fresh terminal tab and reveal the panel."""
        self._show_panel_tab("Terminal")
        self.terminal.new_terminal()

    def _toggle_terminal(self) -> None:
        """Show the terminal as the active bottom panel tab (VS Code Ctrl+`)."""
        dock = getattr(self, "terminal_dock", None)
        if dock is not None and dock.isVisible() and self._panel_tabs.currentWidget() is self.terminal:
            self._toggle_dock_panel()
            return
        self._show_panel_tab("Terminal")
        self.terminal.new_terminal()

    def _clear_terminal(self) -> None:
        active = getattr(self.terminal, "_active", None)
        if active is not None:
            active.output.clear()

    def _kill_terminal(self) -> None:
        """Terminate the running process in the active terminal."""
        active = getattr(self.terminal, "_active", None)
        if active is not None:
            active.kill_process()

    def _toggle_panel_maximize(self) -> None:
        """VS Code 'Maximize Panel Size': hide side docks and grow the panel."""
        dock = getattr(self, "terminal_dock", None)
        if dock is None:
            return
        if not self._panel_maximized:
            self._panel_restore_height = max(dock.height(), 200)
            self._panel_restore_docks = {
                "explorer": self.explorer_dock.isVisible(),
                "agent": self.chat_dock.isVisible(),
            }
            self._panel_maximized = True
            self._choreograph_dock_exit(self.explorer_dock)
            self._choreograph_dock_exit(self.chat_dock)
            self.explorer_dock.hide()
            self.chat_dock.hide()
            target = max(320, int(self.height() * 0.68))
            self.resizeDocks([dock], [target], Qt.Orientation.Vertical)
            dock.setMinimumHeight(240)
            self._sync_dock_rail()
        else:
            self._panel_maximized = False
            self._restore_docks_after_panel()
            self.resizeDocks([dock], [self._panel_restore_height], Qt.Orientation.Vertical)
            self._sync_dock_rail()

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _on_focus_changed(self, _old, new) -> None:
        try:
            from aura.ui.widgets.scroll_focus import sync_scroll_focus

            self._scroll_focus_bars = sync_scroll_focus(getattr(self, "_scroll_focus_bars", []), new)
        except Exception:
            pass
        if new is not None:
            for group in self._editor_groups():
                if new is group or group.isAncestorOf(new):
                    self._mark_active_editor_group()
                    break
        if not getattr(self, "_zen_mode", False) or new is None:
            return
        for group in self._editor_groups():
            if new is group or group.isAncestorOf(new):
                self._set_zen_focus_group(group)
                return

    def _set_zen_focus_group(self, focused_group) -> None:
        if focused_group is None or focused_group is getattr(self, "_zen_focus_group", None):
            return
        self._zen_focus_group = focused_group
        for group in self._editor_groups():
            group.set_zen_focus(
                group is focused_group,
                dim=group is not focused_group,
            )

    def _toggle_zen_mode(self) -> None:
        """VS Code Zen Mode (Ctrl+K Z): hide every chrome surface."""
        surfaces = [
            getattr(self, "titlebar", None),
            self.menuBar(),
            getattr(self, "nav_rail", None),
            self.statusBar(),
            getattr(self, "explorer_dock", None),
            getattr(self, "chat_dock", None),
            getattr(self, "terminal_dock", None),
        ]
        curtain_snapshot = None
        if getattr(self, "_motion_ok", True) and self.isVisible():
            try:
                curtain_snapshot = self.grab()
            except RuntimeError:
                curtain_snapshot = None
        if not self._zen_mode:
            focused_group = self._active_editor_group()
            self._zen_state = {
                f"surface_{i}": bool(widget.isVisible()) for i, widget in enumerate(surfaces) if widget is not None
            }
            for widget in surfaces:
                if widget is not None:
                    widget.hide()
            self._zen_focus_group = None
            self._set_zen_focus_group(focused_group)
            self._zen_mode = True
            self._ambient_intensity = 0.55
            foreground = getattr(self, "foreground_atmosphere", None)
            if foreground is not None:
                foreground.set_zen(True)
            self._play_zen_curtain(curtain_snapshot)
            self.update()
            self._pulse_theme_change(0.9)
            self.statusBar().showMessage("Zen Mode — press Ctrl+K Z to exit", 3000)
            return
        for i, widget in enumerate(surfaces):
            if widget is not None and self._zen_state.get(f"surface_{i}", False):
                widget.show()
        self._zen_mode = False
        self._ambient_intensity = 1.0
        foreground = getattr(self, "foreground_atmosphere", None)
        if foreground is not None:
            foreground.set_zen(False)
        self._zen_focus_group = None
        for group in self._editor_groups():
            group.set_zen_focus(False)
        self._sync_dock_rail()
        self._play_zen_curtain(curtain_snapshot)
        self.update()
        self._pulse_theme_change(0.9)
        self.statusBar().showMessage("Zen Mode off", 2000)

    def _play_zen_curtain(self, snapshot) -> None:
        """Dissolve the previous Zen state over the new layout (motion-gated)."""
        if snapshot is None or not getattr(self, "_motion_ok", True):
            return
        try:
            from aura.ui.widgets.zen_curtain import ZenCurtain

            curtain = ZenCurtain(self, snapshot, getattr(self, "_tokens", None), 380)
        except Exception:
            return
        self._zen_curtain = curtain
        curtain.start()

    def _toggle_reduced_motion(self) -> None:
        """Flip the reduced-motion preference and re-apply the live motion gates."""
        config = self.state.config_service.config
        config.reduce_motion = not bool(getattr(config, "reduce_motion", False))
        self.state.config_service.save()
        self._apply_theme()
        settings = getattr(self, "settings_workspace", None)
        box = getattr(settings, "reduce_motion", None)
        if box is not None and hasattr(box, "setChecked"):
            box.setChecked(bool(config.reduce_motion))
        state = "on \u2014 animations paused" if config.reduce_motion else "off"
        self.statusBar().showMessage(f"Reduced motion {state}", 2500)

    def _toggle_ambient_background(self) -> None:
        """Flip the live aurora canvas on or off without opening Settings."""
        config = self.state.config_service.config
        config.ambient_background = not bool(getattr(config, "ambient_background", True))
        self.state.config_service.save()
        self._apply_theme()
        settings = getattr(self, "settings_workspace", None)
        box = getattr(settings, "ambient_background", None)
        if box is not None and hasattr(box, "setChecked"):
            box.setChecked(bool(config.ambient_background))
        state = "on" if config.ambient_background else "off"
        self.statusBar().showMessage(f"Ambient canvas background {state}", 2500)

    def _set_depth_level(self, level: str) -> None:
        """Set how strongly the 3D room reacts: subtle, balanced or cinematic."""
        level = level if level in ("subtle", "balanced", "cinematic") else "balanced"
        config = self.state.config_service.config
        if getattr(config, "depth_level", "balanced") == level:
            return
        config.depth_level = level
        self.state.config_service.save()
        for editor_group in self._editor_groups():
            if hasattr(editor_group, "set_depth_scale"):
                editor_group.set_depth_scale(self._depth_scale())
        foreground = getattr(self, "foreground_atmosphere", None)
        if foreground is not None:
            foreground.set_depth_scale(self._depth_scale())
        try:
            from aura.ui.widgets.primitives import set_sheen_depth_scale

            set_sheen_depth_scale(self._depth_scale())
        except Exception:
            pass
        self.update()
        group = getattr(self, "_depth_level_group", None)
        if group is not None:
            for action in group.actions():
                action.setChecked(action.data() == level)
        self.statusBar().showMessage(f"Ambient depth set to {level.title()}", 2200)

    def _cycle_depth_level(self) -> None:
        """Advance Subtle → Balanced → Cinematic → Subtle."""
        order = ("subtle", "balanced", "cinematic")
        current = str(getattr(self.state.config_service.config, "depth_level", "balanced") or "balanced").lower()
        try:
            nxt = order[(order.index(current) + 1) % len(order)]
        except ValueError:
            nxt = "balanced"
        self._set_depth_level(nxt)
