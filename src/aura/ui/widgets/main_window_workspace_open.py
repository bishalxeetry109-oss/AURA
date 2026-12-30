"""Workspace opening, indexing and file-open handlers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.branding import APP_DISPLAY_NAME
from aura.ui.dialogs.history_dialog import HistoryDialog
from aura.ui.qt import QFileDialog, QMessageBox, QObject, QRunnable, QThreadPool, Signal


class _WorkspaceGitStatusSignals(QObject):
    done = Signal(str, object)


class _WorkspaceGitStatusWorker(QRunnable):
    """Reads modified paths off the UI thread so opening a workspace never blocks on git."""

    def __init__(self, root: str) -> None:
        super().__init__()
        self.root = root
        self.signals = _WorkspaceGitStatusSignals()

    def run(self) -> None:  # noqa: D102 (QRunnable API)
        paths: set[str] = set()
        try:
            from aura.integrations.git import GitAdapter

            git = GitAdapter(self.root)
            if git.is_repo():
                paths = {e.path for e in git.status().entries}
        except Exception:
            paths = set()
        self.signals.done.emit(self.root, paths)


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
        self._last_auto_revealed_path = None
        settings = self.__dict__.get("settings_workspace")
        if settings is not None:
            settings.set_workspace_root(str(root))
        else:
            self._settings_pending_root = str(root)
        self.explorer.set_roots([str(r) for r in self.state.workspace.roots])
        for group in self._editor_groups():
            group.set_workspace_root(str(root), resolved=root)
        self.explorer_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.search_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.terminal.set_cwd(str(root))
        self.git_panel.set_cwd(str(root))
        self.git_details_panel.set_root(str(root))
        self.tasks_panel.set_root(str(root))
        self.run_debug_panel.set_task_configs([task.label for task in self.tasks_panel.tasks()])
        self.checks_panel.set_cwd(str(root))
        self.changes_panel.set_project_root(str(root))
        try:
            self.preview_panel.set_workspace(
                str(root),
                model_text=self._model_status_text(),
            )
            self._load_workspace_git_status(str(root))
        except Exception:
            pass
        models_panel = self.__dict__.get("local_models_panel")
        if models_panel is not None:
            try:
                models_panel.set_workspace_root(str(root))
                models_panel.refresh()
            except Exception:
                pass
        else:
            self._local_models_pending_root = str(root)
        self.setWindowTitle(f"{APP_DISPLAY_NAME} — {root.name}")
        self.project_label.setText(root.name)
        self.project_label.setToolTip(str(root))
        self._set_title_project(root.name)
        self.output_panel.log(f"Opened workspace: {root}", "Output")
        self.statusBar().showMessage(f"Workspace: {root}", 5000)
        self._refresh_sessions_sidebar()
        self._update_branch_label()
        self._refresh_context()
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
        self._persist_workspace_roots()

    def _load_workspace_git_status(self, root: str) -> None:
        worker = _WorkspaceGitStatusWorker(root)
        worker.signals.done.connect(self._on_workspace_git_status)
        QThreadPool.globalInstance().start(worker)

    def _on_workspace_git_status(self, root: str, paths: object) -> None:
        if str(self.state.workspace.root or "") != root:
            return
        try:
            self.preview_panel.set_workspace(
                root,
                git_modified_paths=set(paths) if paths else set(),
                model_text=self._model_status_text(),
            )
        except Exception:
            pass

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
