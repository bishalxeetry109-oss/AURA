"""Workspace indexing, LSP diagnostics and git context helpers for the main window."""
from __future__ import annotations

from aura.core.context_budget import WorkspaceIndex
from aura.services.indexing_service import _WatchIndexWorker
from aura.services.provider_health_service import _ProviderHealthWorker


class MainWindowWorkspaceMixin:
    @property
    def _workspace_index_cache(self) -> dict[str, WorkspaceIndex]:
        return self.indexing_service._cache

    @property
    def _workspace_index_pending(self) -> set[str]:
        return self.indexing_service._pending

    @property
    def _watch_index_worker(self) -> _WatchIndexWorker | None:
        return self.indexing_service.watch_worker

    @property
    def _provider_health_worker(self) -> _ProviderHealthWorker | None:
        return self.provider_health_service.worker

    @property
    def _workspace_watcher(self):
        return self.workspace_service.watcher

    @property
    def _lsp_supervisor(self):
        return self.workspace_service.lsp_supervisor

    def _on_file_saved_reindex(self, path: str) -> None:
        self.indexing_service.reindex_file(path)

    def _on_workspace_files_changed(self, paths: list) -> None:
        """External file change: incrementally re-index symbols in background."""
        try:
            self.indexing_service.on_files_changed(paths)
            self.workspace_service.sync_lsp_files(list(paths or []))
        except Exception:
            pass
        self._update_index_status()

    def _restart_lsp_supervisor(self, root) -> None:
        """(Re)start workspace language servers for the newly opened root."""
        self.workspace_service.restart_lsp(root)

    def _lsp_diagnostics_text(self, *, limit: int = 40, max_chars: int = 4000) -> str:
        """Merged LSP diagnostics: workspace servers + open-editor clients."""
        from aura.core.lsp_supervisor import format_diagnostic_rows

        rows: list[dict] = []
        seen: set[tuple] = set()

        def _add(row: dict) -> None:
            key = (row.get("path"), row.get("line"), row.get("message"))
            if key not in seen:
                seen.add(key)
                rows.append(row)

        for row in self.workspace_service.diagnostics(limit=limit):
            _add(row)
        try:
            for group in self._editor_groups():
                for row in group.workspace_diagnostics(limit=limit):
                    _add(row)
        except Exception:
            pass
        rows.sort(key=lambda r: (r.get("severity", 1) != 1, str(r.get("path")), r.get("line", 0)))
        return format_diagnostic_rows(rows, max_chars=max_chars)

    def _git_context_text(self, *, limit: int = 20) -> str:
        """Compact git state block (branch, ahead/behind, dirty files) for prompts."""
        root = self.state.workspace.root
        if root is None:
            return ""
        try:
            from aura.integrations.git import GitAdapter

            git = GitAdapter(root)
            if not git.is_repo():
                return ""
            status = git.status()
        except Exception:
            return ""
        head = f"Branch: {status.branch or '(detached)'}"
        if status.ahead or status.behind:
            head += f" (ahead {status.ahead}, behind {status.behind})"
        lines = [head]
        entries = list(status.entries)
        if entries:
            lines.append(f"Uncommitted changes ({len(entries)}):")
            for entry in entries[:limit]:
                lines.append(f"  {entry.index_status}{entry.worktree_status} {entry.path}")
            if len(entries) > limit:
                lines.append(f"  ... {len(entries) - limit} more")
        else:
            lines.append("Working tree clean.")
        return "\n".join(lines)

    def _update_index_status(self) -> None:
        """Show honest workspace-index state in the status bar."""
        label = getattr(self, "index_label", None)
        if label is None:
            return
        try:
            root = self.state.workspace.root
        except Exception:
            root = None
        if root is None:
            label.setText("")
            label.setVisible(False)
            return
        key = str(root)
        pending = key in self._workspace_index_pending
        watch = getattr(self.indexing_service, "watch_worker", None) is not None
        indexed = key in self._workspace_index_cache and self._workspace_index_cache[key].file_count > 0
        if pending or watch:
            label.setText("◌ Indexing…")
            label.setToolTip("Workspace indexing in progress")
        elif indexed:
            label.setText("✓ Indexed")
            label.setToolTip("Workspace index is up to date")
        else:
            label.setText("○ Not indexed")
            label.setToolTip("Workspace has not been indexed yet")
        label.setVisible(self.width() >= 1120)

    def _on_watch_index_done(self) -> None:
        # Keep git/branch indicators fresh after external edits too.
        self._update_index_status()
        try:
            self._update_branch_label()
            refresh = getattr(self.chat_panel, "_refresh_git_strip", None)
            if callable(refresh):
                refresh()
        except Exception:
            pass

    def _prewarm_model(self) -> None:
        self.ai_assistant_service.prewarm()
