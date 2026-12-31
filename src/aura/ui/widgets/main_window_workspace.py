"""Workspace indexing, LSP diagnostics and git context helpers for the main window."""
from __future__ import annotations

from aura.services.provider_health_service import _ProviderHealthWorker


class MainWindowWorkspaceMixin:
    @property
    def _provider_health_worker(self) -> _ProviderHealthWorker | None:
        return self.provider_health_service.worker

    @property
    def _workspace_watcher(self):
        return self.workspace_service.watcher

    @property
    def _lsp_supervisor(self):
        return self.workspace_service.lsp_supervisor

    def _on_workspace_files_changed(self, paths: list) -> None:
        """External file change: keep LSP state in sync without competing with the agent."""
        pending = list(getattr(self, "_deferred_watch_paths", []) or [])
        pending.extend(str(p) for p in (paths or []))
        if self._agent_busy():
            from aura.ui.qt import QTimer

            self._deferred_watch_paths = pending
            timer = getattr(self, "_deferred_watch_timer", None)
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.setInterval(2000)
                timer.timeout.connect(self._flush_deferred_watch_paths)
                self._deferred_watch_timer = timer
            if not timer.isActive():
                timer.start()
            return
        self._deferred_watch_paths = []
        try:
            self.workspace_service.sync_lsp_files(pending)
        except Exception:
            pass

    def _flush_deferred_watch_paths(self) -> None:
        paths = list(getattr(self, "_deferred_watch_paths", []) or [])
        if not paths:
            return
        if self._agent_busy():
            timer = getattr(self, "_deferred_watch_timer", None)
            if timer is not None:
                timer.start()
            return
        self._deferred_watch_paths = []
        try:
            self.workspace_service.sync_lsp_files(paths)
        except Exception:
            pass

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

