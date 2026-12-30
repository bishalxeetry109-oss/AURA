"""Editor close/file-reveal actions and recent-workspace handling for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.branding import APP_DISPLAY_NAME
from aura.core.workspace_rename import apply_rename, find_occurrences
from aura.ui.qt import QFileDialog, QInputDialog, QMessageBox, QTextCursor


class MainWindowFilesMixin:
    def _toggle_find(self) -> None:
        editor = self._active_editor()
        if editor is not None:
            editor.toggle_find()

    def _reopen_closed_editor(self) -> None:
        """Reopen the last closed tab in the focused editor group."""
        if self._active_editor_group().reopen_closed_tab() is None:
            self.statusBar().showMessage("No closed editor to reopen", 2000)

    def _close_active_editor(self) -> None:
        group = self._active_editor_group()
        editor = group.current_editor()
        if editor is not None:
            group.close_tab(group.indexOf(editor))

    def _close_other_editors(self) -> None:
        group = self._active_editor_group()
        editor = group.current_editor()
        if editor is not None:
            group.close_others(editor)

    def _close_editors_to_the_right(self) -> None:
        group = self._active_editor_group()
        editor = group.current_editor()
        if editor is not None:
            group.close_to_right(group.indexOf(editor))

    def _close_editors_to_the_left(self) -> None:
        group = self._active_editor_group()
        editor = group.current_editor()
        if editor is not None:
            group.close_to_left(group.indexOf(editor))

    def _close_saved_editors(self) -> None:
        self._active_editor_group().close_saved()

    def _close_all_editors(self) -> None:
        self._active_editor_group().close_all(force=True)

    def rename_symbol_in_workspace(self) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to rename a symbol", 2500)
            return
        widget = getattr(editor, "editor", None)
        if widget is None:
            return
        cursor = widget.textCursor()
        word = cursor.selectedText().strip()
        if not word:
            probe = QTextCursor(cursor)
            probe.select(QTextCursor.SelectionType.WordUnderCursor)
            word = probe.selectedText().strip()
        if not word or not word.isidentifier():
            self.statusBar().showMessage("Place the caret on an identifier to rename", 3000)
            return
        new_name, ok = QInputDialog.getText(
            self, "Rename Symbol in Workspace", f"Rename '{word}' to:", text=word
        )
        if not ok:
            return
        new_name = str(new_name).strip()
        if not new_name or new_name == word:
            return
        if not new_name.isidentifier():
            self.statusBar().showMessage("Rename cancelled: not a valid identifier", 3000)
            return
        roots = [str(root) for root in self.state.workspace.roots]
        if not roots:
            self.statusBar().showMessage("Open a folder to rename across the workspace", 3000)
            return
        occurrences = find_occurrences(roots, word)
        if not occurrences:
            self.statusBar().showMessage(f"No occurrences of '{word}' in the workspace", 3000)
            return
        total_hits = sum(count for _, count in occurrences)
        listing = [f"{path.name} — {count}" for path, count in occurrences[:12]]
        if len(occurrences) > 12:
            listing.append(f"…and {len(occurrences) - 12} more file(s)")
        prompt = (
            f"Rename '{word}' to '{new_name}' in {total_hits} place(s) across "
            f"{len(occurrences)} file(s)?\n\n" + "\n".join(listing)
        )
        answer = QMessageBox.question(
            self,
            "Rename Symbol in Workspace",
            prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        files_changed, hits_changed, changed = apply_rename(roots, word, new_name)
        changed_set = {str(path.resolve()) for path in changed}
        for group in self._editor_groups():
            for index in range(group.count()):
                tab = group.widget(index)
                if not hasattr(tab, "rename_symbol_to"):
                    continue
                path = getattr(tab, "path", "") or ""
                if path and str(Path(path).resolve()) in changed_set:
                    was_dirty = tab.is_dirty() if hasattr(tab, "is_dirty") else False
                    tab.rename_symbol_to(word, new_name)
                    if not was_dirty:
                        tab._dirty = False  # noqa: SLF001
                        tab.editor.document().setModified(False)
                elif word in tab.text():
                    tab.rename_symbol_to(word, new_name)
        self.statusBar().showMessage(
            f"Renamed '{word}' to '{new_name}' in {hits_changed} place(s) across "
            f"{files_changed} file(s)",
            4000,
        )

    def _open_git_file(self, path: str) -> None:
        root = getattr(self.git_panel, "_cwd", "") or ""
        target = Path(path)
        if not target.is_absolute() and root:
            target = Path(root) / target
        self.editor_tabs.open_file(str(target))

    def _reveal_in_explorer(self, path: str) -> None:
        if not path:
            return
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("files")
        self.explorer.reveal_path(path)

    def _reveal_active_in_explorer(self) -> None:
        editor = self._active_editor()
        path = getattr(editor, "path", "") if editor is not None else ""
        if path:
            self._reveal_in_explorer(str(path))

    def _auto_reveal_active_file(self, path: str) -> None:
        """Keep the Explorer selection in sync with the active editor tab."""
        if not getattr(self, "_auto_reveal_explorer", True) or not path:
            return
        if path == getattr(self, "_last_auto_revealed_path", None):
            return
        self._last_auto_revealed_path = str(path)
        self.explorer.reveal_path(path)

    def _on_file_renamed(self, old_path: str, new_path: str) -> None:
        editor = self.editor_tabs.editor_for_path(old_path)
        if editor is not None:
            editor.path = new_path
            index = self.editor_tabs.indexOf(editor)
            self.editor_tabs.setTabText(index, Path(new_path).name)
            self.editor_tabs.setTabToolTip(index, new_path)

    def _record_recent_file(self, path: str) -> None:
        if not path:
            return
        try:
            self.state.config_service.add_recent_file(path)
        except Exception:
            pass
        self._refresh_hero_recents()

    def _refresh_hero_recents(self) -> None:
        """Sync the empty-editor hero's recent-file and recent-session chips."""
        recents = list(getattr(self.state.config_service.config, "recent_files", []) or [])
        sessions = self._recent_session_chips()
        for group in self._editor_groups():
            group.set_recent_files(recents)
            group.set_recent_sessions(sessions)

    def _recent_session_chips(self) -> list[tuple[str, str]]:
        """Return up to four resumable sessions for the hero, newest first."""
        try:
            root = str(self.state.workspace.root or "")
            if not root:
                return []
            rows: list[tuple[str, str, float]] = []
            for record in self.state.storage.list_sessions(root):
                if getattr(record, "archived", False):
                    continue
                if not any(
                    m.get("role") in ("user", "assistant") for m in (record.messages or [])
                ):
                    continue
                title = (record.title or "").strip() or "Untitled session"
                rows.append((record.id, title, float(record.updated_at or 0)))
            rows.sort(key=lambda item: -item[2])
            return [(sid, title) for sid, title, _ in rows[:4]]
        except Exception:
            return []

    def _rebuild_recent_menu(self) -> None:
        menu = getattr(self, "_open_recent_menu", None)
        if menu is None:
            return
        menu.clear()
        recents = [
            path
            for path in getattr(self.state.config_service.config, "recent_workspaces", []) or []
            if path and Path(path).is_dir()
        ]
        recent_files = [
            path
            for path in getattr(self.state.config_service.config, "recent_files", []) or []
            if path and Path(path).is_file()
        ]
        if not recents and not recent_files:
            empty = menu.addAction("No recent workspaces")
            empty.setEnabled(False)
            return
        for path in recents[:10]:
            action = menu.addAction(f"{Path(path).name}  —  {Path(path).parent}")
            action.setToolTip(path)
            action.triggered.connect(lambda _checked=False, p=path: self.open_workspace(p))
        if recent_files:
            if recents:
                menu.addSeparator()
            header = menu.addAction("Recent Files")
            header.setEnabled(False)
            for path in recent_files[:10]:
                action = menu.addAction(f"{Path(path).name}  —  {Path(path).parent}")
                action.setToolTip(path)
                action.triggered.connect(lambda _checked=False, p=path: self.editor_tabs.open_file(p))
        menu.addSeparator()
        clear_action = menu.addAction("Clear Recently Opened")
        clear_action.triggered.connect(self._clear_recent_workspaces)

    def _clear_recent_workspaces(self) -> None:
        cfg = self.state.config_service.config
        cfg.recent_workspaces = []
        cfg.recent_files = []
        cfg.last_workspace = ""
        self.state.config_service.save()
        self._rebuild_recent_menu()
        self._refresh_hero_recents()
        self.statusBar().showMessage("Recent workspaces cleared", 2500)

    def _close_workspace(self) -> None:
        if not self.state.workspace.roots:
            return
        for group in self._editor_groups():
            if not group.close_all(force=True):
                return
        try:
            self.workspace_service.stop_watching()
        except Exception:
            pass
        self.state.workspace.close_all()
        self.state.config_service.config.last_workspace = ""
        self._persist_workspace_roots()
        self.explorer.set_roots([])
        self.explorer_panel.set_root([])
        self.search_panel.set_root([])
        self.setWindowTitle(APP_DISPLAY_NAME)
        if getattr(self, "project_label", None) is not None:
            self.project_label.setText("No project")
            self.project_label.setToolTip("")
        self._set_title_project("")
        self.output_panel.log("Closed workspace", "Output")
        self.statusBar().showMessage("Workspace closed", 3000)

    def _restore_last_workspace(self) -> None:
        config = self.state.config_service.config
        candidates = [config.last_workspace] + list(getattr(config, "workspace_roots", []) or [])
        existing: list[Path] = []
        seen: set[Path] = set()
        for raw in candidates:
            if not raw:
                continue
            try:
                resolved = Path(raw).expanduser().resolve()
            except Exception:
                continue
            if not resolved.is_dir() or resolved in seen:
                continue
            seen.add(resolved)
            existing.append(resolved)
        if not existing:
            return
        self.open_workspace(str(existing[0]))
        for root in existing[1:]:
            self.open_additional_workspace(str(root))

    def _persist_workspace_roots(self) -> None:
        cfg = self.state.config_service.config
        cfg.workspace_roots = [str(root) for root in self.state.workspace.roots]
        try:
            self.state.config_service.save()
        except Exception:
            pass

    def open_folder_dialog(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Open Workspace", str(Path.home()))
        if path:
            self.open_workspace(path)

    def _add_folder_dialog(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Add Folder to Workspace", str(Path.home()))
        if path:
            self.open_additional_workspace(path)

    def _create_project_dialog(self) -> None:
        """Create a new project folder (with git init) and open it."""
        name, ok = QInputDialog.getText(self, "New Project", "Project name:")
        if not ok or not name.strip():
            return
        name = name.strip()
        base = QFileDialog.getExistingDirectory(self, "Parent Folder for New Project", str(Path.home()))
        if not base:
            return
        target = Path(base) / name
        if target.exists():
            QMessageBox.warning(self, "Already exists", f"{target} already exists.")
            return
        try:
            target.mkdir(parents=True)
            import subprocess

            subprocess.run(
                ["git", "init"], cwd=str(target), check=True, capture_output=True
            )
        except Exception as exc:
            QMessageBox.critical(self, "Project Error", str(exc))
            return
        self.open_workspace(str(target))

    def _attach_file_to_agent_chat(self, path: str) -> None:
        """Attach an explorer file's contents as chat context."""
        target = Path(path)
        try:
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            QMessageBox.critical(self, "Read Error", str(exc))
            return
        self.chat_panel.attach_context(f"File: {target.name}", text[:16000])
        self._select_workspace("agent")

    def _open_terminal_at(self, path: str) -> None:
        """Open (and raise) the terminal dock rooted at an explorer folder."""
        self.terminal.set_cwd(path)
        self.terminal_dock.show()
        self.terminal_dock.raise_()
