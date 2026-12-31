"""Tabs, file compare, outline and timeline views for the main window."""
from __future__ import annotations

import difflib
from pathlib import Path

from aura.ui.qt import QApplication, QFileDialog, QObject, QRunnable, QThreadPool, Signal
from aura.ui.widgets.timeline_view import VersionDiffDialog


class _TimelineGitSignals(QObject):
    done = Signal(str, str, object)  # path, rel, commits


class _TimelineGitWorker(QRunnable):
    """Reads a file's git history off the UI thread."""

    def __init__(self, root: str, rel: str, path: str) -> None:
        super().__init__()
        self.root = root
        self.rel = rel
        self.path = path
        self.signals = _TimelineGitSignals()

    def run(self) -> None:  # noqa: D102 (QRunnable API)
        commits: list[dict] = []
        try:
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(self.root)
            if adapter.is_repo():
                commits = list(adapter.file_log(self.rel) or [])
        except Exception:
            commits = []
        self.signals.done.emit(self.path, self.rel, commits)


class MainWindowViewsMixin:
    def _populate_tabs_menu(self) -> None:
        """Fill the editor-group dropdown with the open tabs (VS Code overflow list)."""
        menu = self._tabs_menu
        menu.clear()
        tabs = self.editor_tabs
        current = tabs.currentIndex()
        for i in range(tabs.count()):
            name = tabs.tabText(i).replace("📌 ", "")
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(i == current)
            action.triggered.connect(lambda _checked=False, idx=i: tabs.setCurrentIndex(idx))
        if tabs.count():
            menu.addSeparator()
        menu.addAction("Split Editor", self._toggle_split_editor)
        menu.addAction("Close Saved", tabs.close_saved)
        menu.addAction("Close All", lambda: tabs.close_all(force=True))

    def _revert_active_file(self) -> None:
        editor = self._active_editor()
        if editor is None or not getattr(editor, "path", None):
            self.statusBar().showMessage("No file editor active", 2000)
            return
        if self.editor_tabs.revert_editor(editor):
            self.statusBar().showMessage(f"Reverted {Path(editor.path).name}", 2500)
        else:
            self.statusBar().showMessage("Revert cancelled", 2000)

    def _find_in_folder(self, path: str) -> None:
        """Scope the Search view to a folder (VS Code Find in Folder)."""
        target = Path(path)
        if target.is_file():
            target = target.parent
        include = ""
        root = self.state.workspace.root
        if root:
            try:
                include = str(target.resolve().relative_to(Path(root).resolve()))
            except ValueError:
                include = str(target)
        include = include.replace("\\", "/")
        if include == ".":
            include = ""
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("search")
        self.search_panel.include_edit.setText(include)
        self.search_panel.query_edit.setFocus()

    def _compare_active_file(self) -> None:
        editor = self._active_editor()
        if editor is None or not getattr(editor, "path", None):
            self.statusBar().showMessage("No file editor active", 2000)
            return
        if not self.editor_tabs.compare_with_saved(editor):
            self.statusBar().showMessage("Could not compare with the saved file", 2000)

    def _compare_active_with_clipboard(self) -> None:
        """Diff the active editor buffer against the system clipboard."""
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("No file editor active", 2000)
            return
        clipboard = QApplication.clipboard()
        text = clipboard.text() if clipboard is not None else ""
        if not text:
            self.statusBar().showMessage("Clipboard is empty", 2000)
            return
        name = Path(editor.path).name if editor.path else "Untitled"
        diff = "".join(
            difflib.unified_diff(
                text.splitlines(keepends=True),
                editor.text().splitlines(keepends=True),
                fromfile="Clipboard",
                tofile=name,
            )
        )
        if not diff:
            diff = f"No differences between {name} and the clipboard.\n"
        key = f"compare-clipboard:{editor.path or 'untitled'}:{len(text)}"
        self.editor_tabs.open_diff(
            key,
            f"{name} \u2194 Clipboard",
            diff,
            icon_path=editor.path or "",
        )
        self.statusBar().showMessage(f"Comparing {name} with the clipboard", 2500)

    def _select_for_compare(self, path: str) -> None:
        """Mark a file as the source for the next Compare with Selected."""
        if not path:
            return
        self._compare_path = str(path)
        self.statusBar().showMessage(f"Selected for compare: {Path(path).name}", 2500)

    def _compare_with_selected(self, path: str) -> None:
        """Diff a file against the marked compare source in a diff tab."""
        source = getattr(self, "_compare_path", None)
        if not source:
            self.statusBar().showMessage("Select a file for compare first", 2500)
            return
        if self._compare_two_files(str(source), str(path)):
            self._compare_path = None

    def _compare_active_with_file(self) -> None:
        """Pick a file and diff the active editor against it."""
        editor = self._active_editor()
        if editor is None or not getattr(editor, "path", None):
            self.statusBar().showMessage("No file editor active", 2000)
            return
        start_dir = self.state.workspace.root or str(Path(editor.path).parent)
        path, _selected = QFileDialog.getOpenFileName(self, "Compare With...", str(start_dir))
        if not path:
            return
        self._compare_two_files(str(editor.path), str(path))

    def _compare_two_files(self, source: str, path: str) -> bool:
        if not source or not path or str(path) == str(source):
            self.statusBar().showMessage("Pick a different file to compare with", 2500)
            return False
        try:
            left = Path(source).read_text(encoding="utf-8", errors="replace")
            right = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            self.statusBar().showMessage("Could not read the files to compare", 3000)
            return False
        left_name, right_name = Path(source).name, Path(path).name
        diff = "".join(
            difflib.unified_diff(
                left.splitlines(keepends=True),
                right.splitlines(keepends=True),
                fromfile=left_name,
                tofile=right_name,
            )
        )
        if not diff:
            diff = f"No differences between {left_name} and {right_name}.\n"
        key = f"compare-files:{source}:{path}"
        self.editor_tabs.open_diff(key, f"{left_name} \u2194 {right_name}", diff, icon_path=str(path))
        self.statusBar().showMessage(f"Comparing {left_name} with {right_name}", 2500)
        return True

    def _on_explorer_sort_order(self, order: str) -> None:
        cfg = self.state.config_service.config
        try:
            cfg.sidebar.sort_order = order
            self.state.config_service.save()
        except Exception:
            pass

    def _toggle_breadcrumbs(self, checked: bool) -> None:
        for group in self._editor_groups():
            group.set_breadcrumbs_visible(bool(checked))
        self.statusBar().showMessage(
            f"Breadcrumbs: {'shown' if checked else 'hidden'}", 2000
        )

    def _toggle_auto_reveal(self, checked: bool) -> None:
        self._auto_reveal_explorer = bool(checked)
        self.statusBar().showMessage(
            f"Auto reveal active file: {'on' if checked else 'off'}", 2000
        )
        if checked:
            editor = self._active_editor()
            if editor is not None and getattr(editor, "path", None):
                self.explorer.reveal_path(editor.path)

    def _refresh_open_editors_view(self) -> None:
        """Sync the Explorer's OPEN EDITORS section with the editor group."""
        view = getattr(self, "open_editors", None)
        tabs = getattr(self, "editor_tabs", None)
        if view is None or tabs is None:
            return
        entries: list[tuple[int, str, bool, bool]] = []
        current = tabs.currentIndex()
        for index in range(tabs.count()):
            widget = tabs.widget(index)
            if not hasattr(widget, "is_dirty"):
                continue
            entries.append(
                (
                    index,
                    str(getattr(widget, "path", "") or ""),
                    bool(widget.is_dirty()),
                    index == current,
                )
            )
        view.set_editors(entries)

    # -- outline (VS Code Explorer outline) --------------------------------
    def _refresh_outline(self) -> None:
        view = getattr(self, "outline_view", None)
        tabs = getattr(self, "editor_tabs", None)
        if view is None or tabs is None:
            return
        editor = tabs.current_editor()
        path = getattr(editor, "path", None) if editor is not None else None
        if editor is None or not path:
            view.set_symbols([])
            return
        try:
            outline = getattr(editor, "outline_symbols", None)
            if callable(outline):
                symbols = outline()
            else:
                text = editor.text()[:400_000]
                from aura.core.symbol_index import extract_symbols

                symbols = extract_symbols(text, Path(path).name)
        except Exception:
            symbols = []
        view.set_symbols(
            [
                (item.kind, item.name, int(item.line_start), item.signature)
                for item in symbols[:200]
            ]
        )
        bar = getattr(editor, "breadcrumb", None)
        if bar is not None and hasattr(bar, "set_cursor_line"):
            line = getattr(editor, "_cursor_cache", None)
            bar.set_cursor_line(int(line.get("line", 1)) if isinstance(line, dict) else 1)

    def _goto_outline_symbol(self, line: int) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is not None and line > 0:
            editor.goto_line(int(line))

    # -- timeline (VS Code Explorer timeline) ------------------------------
    def _timeline_history(self):
        from aura.core.local_history import LocalHistory

        history = getattr(self, "_local_history_store", None)
        if history is None:
            history = LocalHistory()
            self._local_history_store = history
        return history

    def _timeline_git_rel(self, path: str) -> str:
        root = getattr(getattr(self.state, "workspace", None), "root", "") or ""
        if not root or not path:
            return ""
        try:
            return Path(path).resolve().relative_to(Path(str(root)).resolve()).as_posix()
        except (ValueError, OSError):
            return ""

    def _refresh_timeline(self) -> None:
        view = getattr(self, "timeline_view", None)
        tabs = getattr(self, "editor_tabs", None)
        if view is None or tabs is None:
            return
        editor = tabs.current_editor()
        path = getattr(editor, "path", None) if editor is not None else None
        if editor is None or not path:
            view.set_events([])
            return
        local_events: list[dict] = []
        try:
            for entry in self._timeline_history().entries(path):
                local_events.append(
                    {
                        "kind": "local",
                        "timestamp": entry.timestamp,
                        "title": "File saved",
                        "detail": Path(entry.path).name,
                        "payload": {
                            "kind": "local",
                            "path": path,
                            "snapshot": str(entry.path),
                        },
                    }
                )
        except Exception:
            pass
        view.set_events(local_events)
        rel = self._timeline_git_rel(path)
        root = getattr(getattr(self.state, "workspace", None), "root", "") or ""
        if not (rel and root):
            return
        worker = _TimelineGitWorker(str(root), rel, path)
        worker.signals.done.connect(
            lambda p, r, commits, local=list(local_events), target=view: self._apply_timeline_git(
                p, r, commits, local, target
            )
        )
        self._timeline_worker = worker
        QThreadPool.globalInstance().start(worker)

    @staticmethod
    def _git_timeline_events(path: str, rel: str, commits: object) -> list[dict]:
        from datetime import datetime

        events: list[dict] = []
        for commit in commits if isinstance(commits, list) else []:
            if not isinstance(commit, dict):
                continue
            try:
                ts = datetime.fromisoformat(commit["date"]).timestamp()
            except (TypeError, ValueError, OSError, KeyError):
                ts = 0.0
            short = str(commit.get("hash") or "")[:8]
            events.append(
                {
                    "kind": "git",
                    "timestamp": ts,
                    "title": str(commit.get("subject") or "(no subject)"),
                    "detail": f"{short} · {commit.get('author', '')}",
                    "payload": {
                        "kind": "git",
                        "path": path,
                        "rel": rel,
                        "hash": str(commit.get("hash") or ""),
                        "author": str(commit.get("author") or ""),
                        "subject": str(commit.get("subject") or ""),
                    },
                }
            )
        return events

    def _apply_timeline_git(
        self, path: str, rel: str, commits: object, local_events: list[dict], target
    ) -> None:
        try:
            editor = self.editor_tabs.current_editor()
        except RuntimeError:
            return
        current_path = getattr(editor, "path", None) if editor is not None else None
        if path != current_path:
            return
        try:
            target.set_events(list(local_events) + self._git_timeline_events(path, rel, commits))
        except RuntimeError:
            pass

    def _on_file_saved_timeline(self, path: str) -> None:
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            content = None
        if content is not None:
            try:
                self._timeline_history().record(path, content)
            except Exception:
                pass
        self._refresh_timeline()

    def _on_timeline_entry_activated(self, event: object) -> None:
        if not isinstance(event, dict):
            return
        payload = event.get("payload") or {}
        path = str(payload.get("path") or "")
        if not path:
            return
        try:
            current = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            current = ""
        kind = str(event.get("kind") or "local")
        old_text = ""
        title = str(event.get("title") or "Timeline")
        old_label = "Previous"
        new_label = "Current"
        if kind == "local":
            snapshot = Path(str(payload.get("snapshot") or ""))
            try:
                old_text = snapshot.read_text(encoding="utf-8", errors="replace")
            except OSError:
                old_text = ""
            old_label = "Saved"
        elif kind == "git":
            rel = str(payload.get("rel") or self._timeline_git_rel(path))
            root = getattr(getattr(self.state, "workspace", None), "root", "") or ""
            if rel and root:
                try:
                    from aura.integrations.git import GitAdapter

                    old_text = GitAdapter(str(root)).file_at_rev(
                        rel, str(payload.get("hash") or "")
                    )
                except Exception:
                    old_text = ""
            old_label = f"Commit {str(payload.get('hash') or '')[:8]}"
        if not old_text and not current:
            return
        if old_text == current:
            self.statusBar().showMessage("That version matches the current file", 3000)
            return
        dialog = VersionDiffDialog(
            self,
            path=path,
            title=title,
            old_label=old_label,
            old_text=old_text,
            new_label=new_label,
            new_text=current,
        )
        dialog.exec()
        if not dialog.restore_requested:
            return
        try:
            Path(path).write_text(old_text, encoding="utf-8")
        except OSError as exc:
            self.statusBar().showMessage(f"Could not restore: {exc}", 5000)
            return
        for group in self._editor_groups():
            editor = group.editor_for_path(path)
            if editor is not None:
                editor.reload_from_disk()
        self._refresh_timeline()
        self.notify("Restored from Timeline", Path(path).name, "success", 3000)

    # -- notifications (VS Code toast + status-bar entry) -------------------
