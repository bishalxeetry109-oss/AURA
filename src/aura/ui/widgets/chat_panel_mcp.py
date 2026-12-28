"""ChatPanel MCP mixin: MCP server specs and IDE-context wiring."""
from __future__ import annotations

import sys
from pathlib import Path


class ChatPanelMcpMixin:
    def _workspace_mcp_manager(self, root: Path | None = None):
        from aura.integrations.mcp_client import mcp_manager_for_workspace

        return mcp_manager_for_workspace(
            root or self.state.workspace.root,
            getattr(self.state, "mcp_manager", None),
        )

    def set_unsaved_buffers_provider(self, provider) -> None:
        """Install a callable returning {workspace-relative path: buffer text}."""
        self._unsaved_buffers_provider = provider

    def set_ide_state_provider(self, provider) -> None:
        """Install a callable returning IDE state (open editors, diagnostics, test results)."""
        self._ide_state_provider = provider

    def _write_unsaved_overlay_snapshot(self, workspace) -> str:
        """Write the unsaved-buffer snapshot the MCP server overlays on reads."""
        provider = getattr(self, "_unsaved_buffers_provider", None)
        if not callable(provider) or workspace is None:
            return ""
        try:
            files = provider() or {}
        except Exception:
            files = {}
        state_provider = getattr(self, "_ide_state_provider", None)
        state: dict = {}
        if callable(state_provider):
            try:
                extra = state_provider() or {}
                if isinstance(extra, dict):
                    state = extra
            except Exception:
                state = {}
        try:
            from aura.core.config import data_dir
            from aura.core.unsaved_overlay import write_unsaved_overlay

            return str(
                write_unsaved_overlay(data_dir(), Path(workspace), files, state=state)
            )
        except Exception:
            return ""

    def _proposal_drafts_store_path(self) -> Path:
        from aura.core.config import data_dir
        from aura.core.proposal_drafts import DRAFTS_FILENAME, proposal_drafts_path

        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if not task_id:
            return Path(data_dir()) / DRAFTS_FILENAME
        return proposal_drafts_path(data_dir(), task_id)

    def _check_results_store_path(self, workspace: Path) -> Path:
        from aura.core.config import data_dir
        from aura.integrations.ide_context_server import check_results_path

        return check_results_path(
            data_dir(),
            workspace,
            scope=str(getattr(self, "_kilo_task_id", "") or ""),
        )

    def _request_active_check_cancel(self) -> bool:
        """Signal the task-scoped MCP check runner to stop its active process."""
        try:
            root = getattr(self, "_kilo_task_cwd", "") or self.state.workspace.root
            if not root:
                return False
            from aura.integrations.ide_context_server import CHECK_CANCEL_FILENAME

            target = self._check_results_store_path(Path(root)).with_name(
                CHECK_CANCEL_FILENAME
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("cancel", encoding="utf-8")
            return True
        except OSError:
            return False

    def _kilo_mcp_specs(self, root: Path | None = None) -> list[dict]:
        """MCP servers for ``session/new``: the IDE context server first, then user servers."""
        specs: list[dict] = []
        workspace = root or self.state.workspace.root
        if workspace is not None:
            server_args = [
                "-m",
                "aura.integrations.ide_context_server",
                "--root",
                str(workspace),
            ]
            overlay_path = self._write_unsaved_overlay_snapshot(workspace)
            if overlay_path:
                server_args.extend(["--overlay", overlay_path])
            server_args.extend(
                ["--results", str(self._check_results_store_path(workspace))]
            )
            specs.append(
                {
                    "name": "kali-ide-context",
                    "command": sys.executable,
                    "args": server_args,
                    "env": [],
                }
            )

            proposal_args = [
                "-m",
                "aura.integrations.proposal_tool_server",
                "--root",
                str(workspace),
                "--drafts",
                str(self._proposal_drafts_store_path()),
                "--session",
                str(
                    getattr(self, "_kilo_session_id", "")
                    or getattr(self, "_kilo_task_id", "")
                    or ""
                ),
            ]
            specs.append(
                {
                    "name": "kali-ide-proposals",
                    "command": sys.executable,
                    "args": proposal_args,
                    "env": [],
                }
            )
        manager = self._workspace_mcp_manager(workspace)
        if manager is None:
            return specs
        seen = {"kali-ide-context"}
        try:
            configs = manager.servers()
        except Exception:
            return specs
        for cfg in configs:
            if not getattr(cfg, "enabled", True):
                continue
            if manager.is_known_unavailable(cfg.name):
                continue
            try:
                spec = cfg.to_acp_spec()
            except Exception:
                continue
            name = str(spec.get("name") or "")
            if not name or name in seen:
                continue
            seen.add(name)
            specs.append(spec)
        return specs
