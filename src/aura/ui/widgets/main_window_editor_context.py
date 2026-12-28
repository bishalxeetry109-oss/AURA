"""Editor-to-agent context attachment helpers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.core.editor_context import (
    build_chat_context,
    build_compact_chat_context,
    collect_editor_context,
)


class MainWindowEditorContextMixin:
    def _shared_kilo_client(self):
        panel = getattr(self, "chat_panel", None)
        if panel is None:
            return None
        return getattr(panel, "_kilo_acp_client", None)

    def _ide_context_state_for_mcp(self) -> dict:
        """Read-only IDE state for the context server's editor/diagnostics tools (G-08)."""
        root = self.state.workspace.root
        if root is None:
            return {}
        try:
            root_path = Path(root).resolve()
        except OSError:
            return {}
        open_editors: list[dict] = []
        diagnostics: list[dict] = []
        for group in self._editor_groups():
            try:
                paths = group.open_paths()
            except Exception:
                continue
            try:
                current = group.current_editor()
            except Exception:
                current = None
            for path in paths:
                editor = group.editor_for_path(path)
                if editor is None:
                    continue
                try:
                    rel = Path(path).resolve().relative_to(root_path).as_posix()
                except (OSError, ValueError):
                    continue
                cursor = {}
                get_cursor = getattr(editor, "get_cursor_position", None)
                if callable(get_cursor):
                    try:
                        cursor = get_cursor() or {}
                    except Exception:
                        cursor = {}
                is_dirty = getattr(editor, "is_dirty", None)
                try:
                    dirty = bool(is_dirty()) if callable(is_dirty) else False
                except Exception:
                    dirty = False
                open_editors.append(
                    {
                        "path": rel,
                        "active": editor is current,
                        "dirty": dirty,
                        "line": int(cursor.get("line", 1) or 1),
                        "column": int(cursor.get("column", 1) or 1),
                    }
                )
            diag_fn = getattr(group, "workspace_diagnostics", None)
            if callable(diag_fn):
                try:
                    rows = diag_fn(limit=80) or []
                except Exception:
                    rows = []
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    try:
                        rel = (
                            Path(str(row.get("path") or ""))
                            .resolve()
                            .relative_to(root_path)
                            .as_posix()
                        )
                    except (OSError, ValueError):
                        continue
                    diagnostics.append(
                        {
                            "path": rel,
                            "line": row.get("line", 1),
                            "column": row.get("column", 1),
                            "severity": row.get("severity", 3),
                            "message": str(row.get("message") or "")[:300],
                            "source": str(row.get("source") or ""),
                        }
                    )
        test_results = getattr(self.chat_panel, "_last_verify_result", None)
        return {
            "open_editors": open_editors[:50],
            "diagnostics": diagnostics[:80],
            "test_results": test_results if isinstance(test_results, dict) else None,
        }

    def _attachment_fresh_text(self, source: str) -> str | None:
        """Latest text for an attached file source: live buffer first, else disk."""
        if not source:
            return None
        try:
            path = Path(source)
        except (TypeError, ValueError):
            return None
        for group in self._editor_groups():
            try:
                editor = group.editor_for_path(str(path))
            except Exception:
                editor = None
            if editor is None:
                continue
            try:
                return editor.text()
            except Exception:
                break
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def _dirty_editor_buffers(self) -> dict[str, str]:
        """Unsaved editor buffers as {workspace-relative path: text} (G-06)."""
        root = self.state.workspace.root
        if root is None:
            return {}
        try:
            root_path = Path(root).resolve()
        except OSError:
            return {}
        from aura.core.unsaved_overlay import MAX_OVERLAY_FILE_CHARS

        buffers: dict[str, str] = {}
        for group in self._editor_groups():
            try:
                paths = group.open_paths()
            except Exception:
                continue
            for path in paths:
                editor = group.editor_for_path(path)
                is_dirty = getattr(editor, "is_dirty", None)
                if editor is None or not callable(is_dirty) or not is_dirty():
                    continue
                try:
                    rel = Path(path).resolve().relative_to(root_path).as_posix()
                except (OSError, ValueError):
                    continue
                text = editor.text() if hasattr(editor, "text") else ""
                if isinstance(text, str) and text:
                    buffers[rel] = text[:MAX_OVERLAY_FILE_CHARS]
        return buffers

    def _chat_editor_context_block(self) -> str:
        """Compact live-editor block attached to chat prompts (G-05)."""
        editor, context = self._current_editor_context()
        if editor is None or context is None:
            return ""
        try:
            return build_compact_chat_context(context)
        except Exception:
            return ""

    def _current_editor_context(self):
        editor = self._active_editor()
        if editor is None:
            return None, None
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        return editor, collect_editor_context(editor, workspace_root=root)

    def _attach_workspace_context(self, kind: str) -> None:
        if kind in {"active_file", "editor_context"}:
            editor, context = self._current_editor_context()
            if editor is None or context is None:
                self.statusBar().showMessage("No active file open in editor", 3000)
                return
            if not context.text.strip():
                self.statusBar().showMessage("Active file is empty", 3000)
                return
            name = Path(context.path).name if context.path else "Untitled"
            if kind == "editor_context":
                body = build_chat_context(context)
                label = f"Editor context: {name}"
            else:
                body = context.text
                label = f"File: {name}"
            self.chat_panel.attach_context(label, body[:24000], source=context.path)
            self.statusBar().showMessage(f"Attached {name} context to chat", 3000)
            return

        if kind == "diagnostics":
            editor, context = self._current_editor_context()
            if editor is None or context is None:
                self.statusBar().showMessage("No active file open in editor", 3000)
                return
            diags = context.diagnostics
            if not diags:
                diagnostics_fn = getattr(self.editor_tabs, "workspace_diagnostics_text", None)
                text = diagnostics_fn() if callable(diagnostics_fn) else ""
            else:
                lines = []
                for item in diags[:40]:
                    line = item.get("range", {}).get("start", {}).get("line")
                    if isinstance(line, int):
                        line += 1
                    lines.append(f"line {line or '?'}: {item.get('message', '')}")
                text = "\n".join(lines)
            if not text.strip():
                self.statusBar().showMessage("No diagnostics available for the active editor", 3000)
                return
            self.chat_panel.attach_context("Diagnostics", text[:16000])
            self.statusBar().showMessage("Attached editor diagnostics to chat", 3000)
            return

        if kind == "selection":
            editor, context = self._current_editor_context()
            if editor is None or context is None or not context.selection.get("text", "").strip():
                self.statusBar().showMessage("Select code in the editor first", 3000)
                return
            name = Path(context.path).name if context.path else "Untitled"
            self.chat_panel.attach_context(
                f"Selection: {name}", str(context.selection.get("text", ""))[:16000]
            )
            self.statusBar().showMessage(f"Attached selection from {name}", 3000)
            return

        if kind == "git_diff":
            root = self.state.workspace.root
            if root is None:
                self.statusBar().showMessage("Open a workspace first", 3000)
                return
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(str(root))
            try:
                if not adapter.is_repo():
                    self.statusBar().showMessage("Current workspace is not a Git repository", 3000)
                    return
                diff = adapter.diff()
            except Exception as exc:
                self.statusBar().showMessage(f"Git diff failed: {exc}", 4000)
                return
            if not diff.strip():
                self.statusBar().showMessage("Working tree has no unstaged diff", 3000)
                return
            self.chat_panel.attach_context("Git Diff", diff[:24000])
            self.statusBar().showMessage("Attached Git diff to chat", 3000)
            return

        if kind == "workspace":
            root = self.state.workspace.root
            if root is None:
                self.statusBar().showMessage("Open a workspace first", 3000)
                return
            try:
                entries = sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir())[:60]
            except OSError:
                entries = []
            open_tabs = [Path(p).name for p in self.editor_tabs.open_paths()]
            summary = (
                f"Workspace root: {root}\n"
                f"Open tabs: {', '.join(open_tabs) or 'none'}\n"
                f"Top-level entries: {', '.join(entries) or 'none'}"
            )
            self.chat_panel.attach_context(f"Workspace: {root.name}", summary)
            self.statusBar().showMessage("Attached workspace overview to chat", 3000)
            return

        if kind == "kilo_rules":
            from aura.integrations.kilo_config import discover_rules, read_rule_file

            rules = discover_rules(self.state.workspace.root)
            if not rules:
                self.statusBar().showMessage("No Kilo rules or AGENTS.md files found", 3000)
                return
            parts: list[str] = []
            for r in rules[:6]:
                text = read_rule_file(Path(r["path"])).strip()
                if text:
                    parts.append(f"### [{r['scope']}] {r['name']}\n{text[:4000]}")
            if not parts:
                self.statusBar().showMessage("Kilo rule files are empty", 3000)
                return
            self.chat_panel.attach_context("Kilo Rules", "\n\n".join(parts)[:20000])
            self.statusBar().showMessage(f"Attached {len(parts)} rule file(s) to chat", 3000)
