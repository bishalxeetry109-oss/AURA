"""Agent workspace context panel helpers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.core.context_budget import MAX_INDEX_FILES, format_bytes
from aura.ui.qt import QDialog, QVBoxLayout
from aura.ui.widgets.explorer_panel import TAB_FILES, TAB_GIT


class MainWindowContextMixin:
    def _show_agent(self) -> None:
        self._select_workspace("agent")

    def _execute_plan_from_sidebar(self) -> None:
        """Hand the sidebar plan off to the agent chat in Code mode."""
        self._show_chat_dock(True)
        execute = getattr(self.chat_panel, "_execute_active_plan", None)
        if callable(execute):
            execute()

    def _show_spatial_map_dialog(self) -> None:
        """Open the 3D workspace map in a dialog (chat pill: graph icon)."""
        self._refresh_spatial_map()
        dlg = QDialog(self)
        dlg.setWindowTitle("Workspace Map")
        dlg.setModal(False)
        dlg.resize(960, 640)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.spatial_widget)
        dlg.exec()
        # Reparent back so the dialog can be garbage-collected safely.
        page = getattr(self, "intelligence_page", self)
        self.spatial_widget.setParent(page)
        self.spatial_widget.setVisible(True)

    def _refresh_spatial_map(self) -> None:
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        git_modified: set[str] = set()
        if root:
            try:
                from aura.integrations.git import GitAdapter

                adapter = GitAdapter(root)
                if adapter.is_repo():
                    git_modified = {e.path.replace("\\", "/") for e in adapter.status().entries}
            except Exception:
                git_modified = set()
        model_text = self._model_status_text()
        self.spatial_widget.set_workspace(root, git_modified_paths=git_modified, model_text=model_text)

    def _toggle_context(self) -> None:
        """Toggle the left Explorer sidebar (VS Code Ctrl+B parity)."""
        self._toggle_explorer_dock()

    def _context_payload(
        self, key: str
    ) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]], list[str], str, str]:
        """Build sidebar content from real application state only."""
        root = self.state.workspace.root
        project = str(root) if root else "No project open"
        cfg = self.state.config_service.config

        if key == "agent":
            mode_label = getattr(self.chat_panel, "_mode_label", "") or "Code"
            task = self.chat_panel.task_title.text() if self.chat_panel.task_card.isVisible() else ""
            memory_count = 0
            if root and self.state.project_memory is not None:
                try:
                    memory_count = len(self.state.project_memory.facts(root))
                except Exception:
                    memory_count = 0
            rows = [
                ("Project", project),
                ("Mode", mode_label),
                ("Agent status", self.chat_panel.status_label.text() or "Ready"),
                ("Current task", task or "No task started in this session"),
                ("Project memory", f"{memory_count} facts indexed" if root else "No project"),
            ]
            files: list[str] = []
            if root:
                stats = self._workspace_index(root)
                if stats.file_count:
                    rows.append(
                        (
                            "Workspace index",
                            f"{stats.file_count} files · {stats.dir_count} dirs"
                            f" · {format_bytes(stats.total_bytes)}",
                        )
                    )
                    if stats.top_languages:
                        langs = ", ".join(
                            f"{name} ({count})" for name, count in stats.top_languages[:3]
                        )
                        rows.append(("Top languages", langs))
                    if stats.truncated:
                        rows.append(("Index note", f"Scan capped at {MAX_INDEX_FILES} files"))
                    files = [
                        entry if Path(entry).is_absolute() else str(Path(root) / entry)
                        for entry in stats.entrypoints
                    ]
            actions = [
                ("New task", "agent.new"),
                ("Clear conversation", "agent.clear"),
            ]
            if root:
                actions.append(("Reindex project", "memory.refresh"))
            note = "" if root else "Open a project so the agent has a workspace."
            return ("Agent", rows, actions, files, note, "Kilo Code task workspace")

        if key == "editor":
            files = self.editor_tabs.open_paths()
            active = self.editor_tabs.current_editor()
            rows = [
                ("Project", project),
                ("Open files", str(len(files))),
                ("Active file", Path(active.path).name if active and active.path else "None"),
            ]
            note = "" if files else "No files open. Use Quick Open (Ctrl+P)."
            return ("Editor", rows, [("Open file…", "editor.open")], files, note, "Current editor")

        if key in ("repository", "git"):
            branch = "Not a Git repository"
            changes = "—"
            if root:
                from aura.integrations.git import GitAdapter

                adapter = GitAdapter(str(root))
                try:
                    if adapter.is_repo():
                        status = adapter.status()
                        branch = status.branch or "Detached HEAD"
                        changes = str(len(status.entries))
                except Exception:
                    branch = "Git status unavailable"
            rows = [("Root", project), ("Branch", branch), ("Changed files", changes)]
            actions = [("Open explorer", "repo.explorer"), ("Open Git", "repo.git")]
            return (
                "Repository" if key == "repository" else "Git",
                rows,
                actions,
                [],
                "" if root else "Open a project folder to browse files.",
                "Files, changes and branch",
            )

        if key == "terminal":
            rows = [
                ("Working directory", getattr(self.terminal, "_cwd", "—")),
                ("Shell", self.terminal._default_shell()),
            ]
            return (
                "Terminal",
                rows,
                [("Open terminal", "terminal.open")],
                [],
                "",
                "Local shell sessions",
            )

        if key == "preview":
            url = self.preview_panel.url_edit.text().strip() or "Not set"
            rows = [("Preview URL", url), ("Embedded browser", "Unavailable in this build")]
            return (
                "Preview",
                rows,
                [("Open preview panel", "preview.open")],
                [],
                "This PySide6 build has no QtWebEngine, so preview opens in your browser.",
                "Local web preview",
            )

        if key == "automation":
            runs = self.automation_panel.engine.list_runs(limit=5)
            workflows = self.automation_panel.engine.list_workflows()
            last = runs[0].summary if runs else "No runs yet"
            rows = [
                ("Workflows", str(len(workflows))),
                ("Enabled", str(len([w for w in workflows if w.enabled]))),
                ("Last run", last),
            ]
            return (
                "Automation",
                rows,
                [("Open automations", "automation.open"), ("Refresh index", "memory.refresh")],
                [],
                "Automations run local workflows. Agent-task actions use the configured Kilo/runtime settings.",
                "Workflows and schedules",
            )

        rows = [
            ("Theme", cfg.theme),
            ("Provider", cfg.ai.provider),
            ("Model", cfg.ai.model_name or cfg.ai.model_path or "none"),
        ]
        return (
            "Settings",
            rows,
            [("Open settings", "settings.open")],
            [],
            "",
            "Application configuration",
        )

    def _refresh_context(self) -> None:
        if not hasattr(self, "context_sidebar"):
            return
        title, rows, actions, files, note, subtitle = self._context_payload(
            self._current_workspace
        )
        self.context_sidebar.set_content(
            self._current_workspace,
            title,
            rows=rows,
            actions=actions,
            files=files,
            note=note,
            subtitle=subtitle,
        )

    def _on_context_action(self, action_id: str) -> None:
        if action_id == "agent.new":
            self._select_workspace("agent")
            self.chat_panel.input.setFocus()
        elif action_id == "agent.clear":
            self.chat_panel.clear_chat()
        elif action_id == "editor.open":
            self.open_file_dialog()
        elif action_id == "repo.explorer":
            self._focus_explorer_tab(TAB_FILES)
        elif action_id == "repo.git":
            self._focus_explorer_tab(TAB_GIT)
        elif action_id == "terminal.open":
            self.statusBar().showMessage("The agent runs terminal commands on this device", 3000)
        elif action_id == "preview.open":
            self.preview_panel.open_external()
        elif action_id == "settings.open":
            self.open_settings()
        elif action_id == "automation.open":
            self._select_workspace("automation")
        elif action_id == "memory.refresh":
            self._reindex_project()
        self._refresh_context()
