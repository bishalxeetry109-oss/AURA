"""Workspace opening, indexing and file-open handlers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.branding import APP_DISPLAY_NAME
from aura.core.context_budget import WorkspaceIndex
from aura.ui.dialogs.history_dialog import HistoryDialog
from aura.ui.qt import QFileDialog, QMessageBox


class MainWindowWorkspaceOpenMixin:
    def _insert_code_into_editor(self, code: str) -> None:
        editor = self._active_editor()
        if editor is None:
            editor = self._active_editor_group().new_untitled()
        editor.editor.insertPlainText(code)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        editor.editor.setFocus()
        self.statusBar().showMessage("Inserted code block into editor", 3000)

    def open_workspace(self, path: str) -> None:
        try:
            root = self.workspace_service.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Workspace Error", str(exc))
            return
        self._rebuild_recent_menu()
        self.settings_workspace.set_workspace_root(str(root))
        self.explorer.set_roots([str(r) for r in self.state.workspace.roots])
        for group in self._editor_groups():
            group.set_workspace_root(str(root))
        self.explorer_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.search_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.terminal.set_cwd(str(root))
        self.git_panel.set_cwd(str(root))
        self.git_details_panel.set_root(str(root))
        self.tasks_panel.set_root(str(root))
        self.run_debug_panel.set_task_configs([task.label for task in self.tasks_panel.tasks()])
        self.checks_panel.set_cwd(str(root))
        self.changes_panel.set_project_root(str(root))
        self._workspace_index_cache.clear()
        try:
            modified_paths: set[str] = set()
            from aura.integrations.git import GitAdapter

            git = GitAdapter(str(root))
            if git.is_repo():
                modified_paths = {e.path for e in git.status().entries}
            self.preview_panel.set_workspace(
                str(root),
                git_modified_paths=modified_paths,
                model_text=self._model_status_text(),
            )
        except Exception:
            pass
        try:
            self.local_models_panel.set_workspace_root(str(root))
            self.local_models_panel.refresh()
        except Exception:
            pass
        self.setWindowTitle(f"{APP_DISPLAY_NAME} — {root.name}")
        self.project_label.setText(root.name)
        self.project_label.setToolTip(str(root))
        self._set_title_project(root.name)
        self.output_panel.log(f"Opened workspace: {root}", "Output")
        self.statusBar().showMessage(f"Workspace: {root}", 5000)
        self._refresh_sessions_sidebar()
        self._update_branch_label()
        self._reindex_project(quiet=True)
        self._refresh_context()
        self._update_index_status()
        self._maybe_generate_repo_rules(root)
        try:
            self.workspace_service.start_watching(root)
        except Exception:
            pass
        self.workspace_service.restart_lsp(root)
        supervisor = self.workspace_service.lsp_supervisor
        for group in self._editor_groups():
            group.set_lsp_supervisor(supervisor)
        if bool(getattr(self.state.config_service.config.editor, "restore_session", True)):
            try:
                self.editor_tabs.restore_last_session(str(root))
            except Exception:
                pass
        try:
            self.chat_panel.warm_context_indexes(str(root))
        except Exception:
            pass
        self._persist_workspace_roots()

    def _maybe_generate_repo_rules(self, root) -> None:
        """Spawn AGENTS.md / .kilocode rules on a worker when none exist."""
        self.workspace_service.generate_repo_rules(root)

    def _on_repo_rules_generated(self, message: str) -> None:
        self.output_panel.log(message, "Output")
        self.statusBar().showMessage(message, 5000)

    def _open_agent_worktree(self, path: str) -> None:
        """Open a worktree path as the primary workspace for an agent run.

        ``WorkspaceManager.open`` only sets the primary root when none exists,
        so reset roots first — otherwise the worktree would land as a
        secondary root while Kilo sessions stay scoped to the old checkout.
        """
        self.state.workspace.close_all()
        self.open_workspace(path)

    def open_additional_workspace(self, path: str) -> None:
        """Add ``path`` as an additional workspace root (non-primary)."""
        primary = self.state.workspace.root
        try:
            self.workspace_service.open_additional(path)
        except Exception as exc:
            QMessageBox.critical(self, "Workspace Error", str(exc))
            return
        if primary is not None:
            self.state.config_service.config.last_workspace = str(primary)
        root = str(self.state.workspace.root_for_path(path) or path)
        # Register the additional root with panels that support multiple roots.
        roots = [str(r) for r in self.state.workspace.roots]
        self.explorer.set_roots(roots)
        self.explorer_panel.set_root(roots)
        self.search_panel.set_root(roots)
        self.output_panel.log(f"Added workspace root: {root}", "Output")
        self.statusBar().showMessage(f"Added workspace root: {root}", 5000)
        self.notify("Folder added to workspace", Path(root).name, "success", 3000)
        self._persist_workspace_roots()

    def _remove_workspace_folder(self, path: str) -> None:
        """Remove one root from a multi-root workspace and refresh views."""
        try:
            self.state.workspace.close(path)
        except Exception:
            pass
        roots = [str(r) for r in self.state.workspace.roots]
        self.explorer.set_roots(roots)
        self.explorer_panel.set_root(roots)
        self.search_panel.set_root(roots)
        remaining = ", ".join(Path(r).name for r in roots) or "no folders"
        self.output_panel.log(f"Removed workspace root: {path}", "Output")
        self.statusBar().showMessage(f"Workspace folders: {remaining}", 4000)
        self._persist_workspace_roots()

    def _workspace_index(self, root) -> WorkspaceIndex:
        """Cached workspace index stats; the walk runs on a worker thread."""
        return self.indexing_service.workspace_index(root)

    def _compute_workspace_index(self, key: str, root) -> None:
        self.indexing_service._compute_index(key, root)

    def _reindex_project(self, quiet: bool = False) -> None:
        """Scan the open project into local memory (off the GUI thread)."""
        if not self.indexing_service.reindex_project(quiet=quiet) and not quiet:
            self.statusBar().showMessage("Open a project to index memory", 3000)

    def _on_reindex_finished(self, count: int) -> None:
        quiet = self.indexing_service._reindex_quiet
        if count < 0:
            error = getattr(self.indexing_service, "_reindex_error", "")
            if error:
                self.output_panel.log(f"Project memory scan failed: {error}", "Error")
            if not quiet:
                self.statusBar().showMessage("Project memory scan failed", 4000)
            return
        self.output_panel.log(f"Project memory: {count} facts indexed", "Output")
        if not quiet:
            self.statusBar().showMessage(f"Project memory: {count} facts indexed", 4000)
        self._refresh_context()
        self._update_index_status()

    def open_history(self) -> None:
        root = self.state.workspace.root
        if root is None:
            self.statusBar().showMessage("Open a project to see session history", 3000)
            return
        dialog = HistoryDialog(self.state.storage, str(root), self)
        if not dialog.exec() or not dialog.chosen_id:
            return
        if self.chat_panel.load_session(dialog.chosen_id):
            self._select_workspace("agent")
            self.statusBar().showMessage("Session restored", 3000)
            self._refresh_context()
        else:
            self.statusBar().showMessage("Could not open session", 4000)

    def open_file_dialog(self) -> None:
        start = str(self.state.workspace.root or Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open File", start)
        if path:
            self.editor_tabs.open_file(path)

    def _open_file_at_line(self, path: str, line: int) -> None:
        editor = self.editor_tabs.open_file(path)
        editor.goto_line(line)

    _LANGUAGE_NAMES = {
        "python": "Python",
        "javascript": "JavaScript",
        "typescript": "TypeScript",
        "tsx": "TypeScript React",
        "jsx": "JavaScript React",
        "json": "JSON",
        "jsonc": "JSON with Comments",
        "markdown": "Markdown",
        "html": "HTML",
        "css": "CSS",
        "rust": "Rust",
        "go": "Go",
        "cpp": "C++",
        "c": "C",
        "csharp": "C#",
        "java": "Java",
        "ruby": "Ruby",
        "php": "PHP",
        "shell": "Shell Script",
        "yaml": "YAML",
        "toml": "TOML",
        "xml": "XML",
        "sql": "SQL",
    }
