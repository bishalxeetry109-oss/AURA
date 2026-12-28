"""Branch actions, editor switching and terminal run commands for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import QApplication, QInputDialog, QMenu
from aura.ui.widgets.editor_switcher import EditorSwitcher
from aura.ui.widgets.workspace_symbols import WorkspaceSymbolDialog


class MainWindowEditorCommandsMixin:
    def _show_branch_picker(self) -> None:
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            self._select_workspace("git")
            return
        try:
            branches = adapter.branches()
            current = adapter.current_branch()
        except Exception as exc:
            self.statusBar().showMessage(f"Git error: {exc}", 3000)
            return
        menu = QMenu(self)
        for branch in branches:
            action = menu.addAction(branch)
            action.setCheckable(True)
            action.setChecked(branch == current)
            action.triggered.connect(lambda _checked=False, name=branch: self._switch_branch_from_status(name))
        menu.addSeparator()
        menu.addAction("Create New Branch…", self._prompt_new_branch)
        menu.addAction("Rename Current Branch…", self._prompt_rename_branch)
        menu.addAction("Delete Branch…", self._prompt_delete_branch)
        menu.addAction("Show Git Panel", lambda: self._select_workspace("git"))
        menu.exec(self.mapToGlobal(self.branch_label.rect().bottomLeft()))

    def _prompt_new_branch(self) -> None:
        name, ok = QInputDialog.getText(self, "Create Branch", "New branch name:")
        if ok:
            self._create_branch_from_status(name.strip())

    def _prompt_delete_branch(self) -> None:
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            current = adapter.current_branch()
            branches = [b for b in adapter.branches() if b != current]
        except Exception as exc:
            self.statusBar().showMessage(f"Git error: {exc}", 3000)
            return
        if not branches:
            self.statusBar().showMessage("No other local branches to delete", 2500)
            return
        name, ok = QInputDialog.getItem(self, "Delete Branch", "Branch:", branches, 0, False)
        if ok:
            self._delete_branch_from_status(name)

    def _delete_branch_from_status(self, branch: str) -> None:
        if not branch:
            return
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            adapter.delete_branch(branch)
        except Exception as exc:
            self.statusBar().showMessage(f"Delete branch failed: {exc}", 3000)
            return
        self._update_branch_label()
        self.git_panel.refresh()
        self.statusBar().showMessage(f"Deleted branch {branch}", 2500)

    def _prompt_rename_branch(self) -> None:
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            current = adapter.current_branch()
        except Exception as exc:
            self.statusBar().showMessage(f"Git error: {exc}", 3000)
            return
        name, ok = QInputDialog.getText(self, "Rename Branch", "New branch name:", text=current)
        if ok:
            self._rename_branch_from_status(name.strip())

    def _rename_branch_from_status(self, new_name: str) -> None:
        if not new_name:
            return
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            if new_name == adapter.current_branch():
                return
            adapter.rename_current_branch(new_name)
        except Exception as exc:
            self.statusBar().showMessage(f"Rename branch failed: {exc}", 3000)
            return
        self._update_branch_label()
        self.git_panel.refresh()
        self.statusBar().showMessage(f"Renamed branch to {new_name}", 2500)

    def _create_branch_from_status(self, branch: str) -> None:
        if not branch:
            return
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            adapter.create_branch(branch)
            adapter.switch_branch(branch)
        except Exception as exc:
            self.statusBar().showMessage(f"Create branch failed: {exc}", 3000)
            return
        self._update_branch_label()
        self.git_panel.refresh()
        self.statusBar().showMessage(f"Created and switched to branch {branch}", 2500)

    def _switch_branch_from_status(self, branch: str) -> None:
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            adapter.switch_branch(branch)
        except Exception as exc:
            self.statusBar().showMessage(f"Branch switch failed: {exc}", 3000)
            return
        self._update_branch_label()
        self.git_panel.refresh()
        self.statusBar().showMessage(f"Switched to branch {branch}", 2500)

    def _copy_active_path(self, relative: bool = False) -> None:
        editor = self._active_editor()
        path = getattr(editor, "path", "") if editor is not None else ""
        if not path:
            self.statusBar().showMessage("No active file to copy path for", 2000)
            return
        text = self.editor_tabs.relative_path_for(path) if relative else str(path)
        QApplication.clipboard().setText(text)
        self.statusBar().showMessage(f"Copied {text}", 2500)

    def _go_to_bracket(self) -> None:
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "goto_bracket"):
            return
        if not editor.goto_bracket():
            self.statusBar().showMessage("No matching bracket found", 2000)

    def _go_to_workspace_symbol(self) -> None:
        roots = [str(r) for r in self.state.workspace.roots]
        if not roots:
            root = getattr(self.state.workspace, "root", None)
            if root is not None:
                roots = [str(root)]
        if not roots:
            self.statusBar().showMessage("Open a folder to search workspace symbols", 2500)
            return
        dialog = WorkspaceSymbolDialog(roots, self)
        dialog.symbol_selected.connect(self._open_file_at_line)
        dialog.exec()

    def _active_editor(self):
        focus = QApplication.focusWidget()
        if focus is not None:
            for group in self._editor_groups():
                if focus is group or group.isAncestorOf(focus):
                    editor = group.current_editor()
                    if editor is not None:
                        return editor
        for group in self._editor_groups():
            editor = group.current_editor()
            if editor is not None:
                return editor
        return None

    def _remember_editor_path(self, path: str) -> None:
        """Keep a short most-recently-used order for the Ctrl+Tab switcher."""
        if not path:
            return
        mru = getattr(self, "_editor_mru", None)
        if mru is None:
            self._editor_mru = mru = []
        try:
            mru.remove(path)
        except ValueError:
            pass
        mru.insert(0, path)
        del mru[40:]

    def _editor_switch_entries(self) -> tuple[list[dict], int]:
        """Open editors across visible groups, sorted by recent use."""
        mru = getattr(self, "_editor_mru", []) or []
        entries: list[dict] = []
        active_key: tuple[int, int] | None = None
        order = 0
        for group_index, group in enumerate(self._editor_groups()):
            if not group.isVisible():
                continue
            current = group.currentIndex()
            for tab_index in range(group.count()):
                editor = group.widget(tab_index)
                path = str(getattr(editor, "path", "") or "")
                label = group.tabText(tab_index).strip() or (Path(path).name if path else "Untitled")
                parent_name = Path(path).parent.name if path else ""
                if path and path in mru:
                    rank = mru.index(path)
                else:
                    rank = 1000 + order
                entries.append(
                    {
                        "group_index": group_index,
                        "tab_index": tab_index,
                        "path": path,
                        "label": label,
                        "detail": parent_name or "Untitled",
                        "group": f"Group {group_index + 1}" if group_index else "",
                        "rank": rank,
                        "order": order,
                    }
                )
                if tab_index == current:
                    active_key = (group_index, tab_index)
                order += 1
        entries.sort(key=lambda entry: (entry["rank"], entry["order"]))
        active_index = 0
        for index, entry in enumerate(entries):
            if (entry["group_index"], entry["tab_index"]) == active_key:
                if len(entries) > 1:
                    active_index = (index + 1) % len(entries)
                break
        return entries, active_index

    def _show_editor_switcher(self, backward: bool = False) -> None:
        """VS Code-style Ctrl+Tab switcher over the visible editor groups."""
        entries, active_index = self._editor_switch_entries()
        if len(entries) < 2:
            self.statusBar().showMessage("No other open editors", 2000)
            return
        if backward:
            active_index = (active_index - 2) % len(entries)
        existing = getattr(self, "_editor_switcher", None)
        if existing is not None:
            try:
                existing.close()
            except Exception:
                pass
        switcher = EditorSwitcher(entries, active_index, self)
        switcher.chosen.connect(self._activate_switcher_entry)
        switcher.finished.connect(lambda _result: setattr(self, "_editor_switcher", None))
        self._editor_switcher = switcher
        switcher.show()

    def _activate_switcher_entry(self, entry: dict) -> None:
        groups = self._editor_groups()
        group_index = int(entry.get("group_index", 0))
        tab_index = int(entry.get("tab_index", 0))
        if not (0 <= group_index < len(groups)):
            return
        group = groups[group_index]
        if not (0 <= tab_index < group.count()):
            return
        group.setCurrentIndex(tab_index)
        group.setFocus()
        self._remember_editor_path(str(entry.get("path") or ""))

    def _run_editor_op(self, name: str, *args) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to use editor actions", 2000)
            return
        method = getattr(editor, name, None)
        if callable(method):
            method(*args)

    def _run_active_file_in_terminal(self) -> None:
        """VS Code Run menu: execute the active file in the integrated terminal."""
        editor = self._active_editor()
        path = editor.path if editor is not None else ""
        if not path:
            self.statusBar().showMessage("Open a file to run", 3000)
            return
        suffix = Path(path).suffix.lower()
        if suffix in {".py", ".pyw"}:
            command = f'python "{path}"'
        elif suffix in {".js", ".mjs", ".cjs"}:
            command = f'node "{path}"'
        elif suffix in {".ts"}:
            command = f'npx tsx "{path}"'
        elif suffix in {".sh", ".bash"}:
            command = f'bash "{path}"'
        elif suffix in {".ps1"}:
            command = f'powershell -File "{path}"'
        else:
            self.statusBar().showMessage(f"No run configuration for {suffix or 'this file'}", 3000)
            return
        self._show_panel_tab("Terminal")
        active = getattr(self.terminal, "_active", None)
        if active is not None:
            active.input.setText(command)
            active._run_command()
            self.statusBar().showMessage(f"Running {Path(path).name}", 3000)

    def _run_selected_text_in_terminal(self) -> None:
        """VS Code terminal command: send the editor selection to the terminal."""
        editor = self._active_editor()
        text = ""
        if editor is not None:
            widget = getattr(editor, "editor", None)
            cursor = widget.textCursor() if widget is not None else None
            if cursor is not None and cursor.hasSelection():
                text = cursor.selectedText().replace("\u2029", "\n")
        if not text.strip():
            self.statusBar().showMessage("Select text to run in the terminal", 2500)
            return
        self._show_panel_tab("Terminal")
        if not self.terminal.run_in_active(text):
            self.statusBar().showMessage("No active terminal", 2500)
            return
        first = text.strip().splitlines()[0].strip()
        self.statusBar().showMessage(f"Running {first[:48]}", 3000)
