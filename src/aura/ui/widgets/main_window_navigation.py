"""Editor navigation and command-palette helpers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import QInputDialog
from aura.ui.widgets.command_palette import _fuzzy_score


class MainWindowNavigationMixin:
    def _go_back(self) -> None:
        if self.editor_tabs.go_back():
            self.workspace_stack.setCurrentWidget(self.editor_split_container)
        else:
            self.statusBar().showMessage("No previous editor location", 2000)

    def _go_forward(self) -> None:
        if self.editor_tabs.go_forward():
            self.workspace_stack.setCurrentWidget(self.editor_split_container)
        else:
            self.statusBar().showMessage("No next editor location", 2000)

    def _go_to_last_edit_location(self) -> None:
        group = self._active_editor_group()
        if group.go_to_last_edit_location():
            self.workspace_stack.setCurrentWidget(self.editor_split_container)
        else:
            self.statusBar().showMessage("No previous edit location", 2000)

    def _go_to_line(self) -> None:
        if self.editor_tabs.go_to_line():
            self.workspace_stack.setCurrentWidget(self.editor_split_container)

    def _show_quick_fix(self) -> None:
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a file to use Quick Fix", 2500)
            return
        cursor = editor.get_cursor_position()
        actions = editor.code_actions(cursor.get("line", 1), cursor.get("column", 1))
        if not actions:
            self.statusBar().showMessage("No code actions available", 3000)
            return
        labels = []
        items = []
        for action in actions:
            title = str(action.get("title") or "")
            if not title:
                command = action.get("command") or {}
                title = str(command.get("title") or "") if isinstance(command, dict) else ""
            if not title:
                continue
            items.append(action)
            labels.append(title)
        if not items:
            self.statusBar().showMessage("No applicable code actions", 3000)
            return
        choice, ok = QInputDialog.getItem(
            self,
            "Quick Fix",
            "Choose a code action",
            labels,
            0,
            False,
        )
        if not ok or not choice:
            return
        action = items[labels.index(choice)]
        if editor.apply_code_action(action):
            self._refresh_problems()
            self.statusBar().showMessage(f"Applied: {action.get('title', '')}", 3000)
        else:
            self.statusBar().showMessage(
                f"Code action not applicable: {action.get('title', '')}", 3500
            )

    def _find_all_references(self) -> None:
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a file to find references", 2500)
            return
        cursor = editor.get_cursor_position()
        results = editor.references(cursor.get("line", 1), cursor.get("column", 1))
        if not results:
            self.statusBar().showMessage("No references found", 3000)
            return
        labels = []
        items = []
        seen = set()
        for item in results:
            key = (str(item["path"]), int(item["line"]), int(item["column"]))
            if key in seen:
                continue
            seen.add(key)
            items.append(item)
            labels.append(f"{Path(str(item['path'])).name}:{item['line']}:{item['column']}")
        choice, ok = QInputDialog.getItem(
            self,
            "Find All References",
            f"{len(items)} reference{'s' if len(items) != 1 else ''}",
            labels,
            0,
            False,
        )
        if not ok or not choice:
            return
        target = items[labels.index(choice)]
        self.editor_tabs.open_file(
            str(target["path"]),
            line=max(1, int(target.get("line") or 1)),
        )

    def _go_to_definition(self) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is None:
            return
        cursor = editor.get_cursor_position()
        editor.goto_definition(int(cursor.get("line", 1)), int(cursor.get("column", 1)))

    def _go_to_definition_to_side(self) -> None:
        """Resolve the definition under the caret and open it in the split group."""
        group = self._active_editor_group()
        if not group.goto_definition_side():
            self.statusBar().showMessage("Open a file to go to its definition", 2000)

    def _save_active_editor(self) -> None:
        """Save the focused editor in whichever group owns focus (Ctrl+S)."""
        editor = self._active_editor()
        if editor is None:
            return
        self._active_editor_group().save_editor(editor)

    def _save_active_editor_as(self) -> None:
        """Save As for the focused editor in whichever group owns focus."""
        editor = self._active_editor()
        if editor is None:
            return
        self._active_editor_group().save_editor_as(editor)

    def _save_all_editors(self) -> None:
        """Save dirty editors in every split group (VS Code Save All)."""
        for group in self._editor_groups():
            group.save_all()

    def _save_without_formatting(self) -> None:
        """Save the active editor, skipping format-on-save (Ctrl+K S)."""
        editor = self._active_editor()
        if editor is None:
            return
        group = self._active_editor_group()
        if not group.save_editor(editor, format_code=False):
            self.statusBar().showMessage("Could not save the active file", 2000)

    def _peek_definition(self) -> None:
        """Preview the definition under the caret inline (Alt+F12)."""
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "peek_definition"):
            return
        cursor = editor.get_cursor_position()
        if not editor.peek_definition(
            int(cursor.get("line", 1)), int(cursor.get("column", 1))
        ):
            self.statusBar().showMessage("No definition found", 2000)

    def _go_to_implementation(self) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is None or not hasattr(editor, "goto_implementation"):
            return
        cursor = editor.get_cursor_position()
        editor.goto_implementation(int(cursor.get("line", 1)), int(cursor.get("column", 1)))

    def _quick_command_rows(self, query: str):
        """Provider for Quick Open `>` mode: run any command palette entry."""
        palette = getattr(self, "_quick_command_palette", None)
        if palette is None:
            palette = self._build_command_palette()
            self._quick_command_palette = palette
        needle = (query or "").strip()
        scored: list[tuple[int, str, object]] = []
        for _id, label, callback, _icon in palette._commands:  # noqa: SLF001
            if needle:
                score = _fuzzy_score(needle, label)
                if not score:
                    continue
            else:
                score = 1
            scored.append((score, label, callback))
        scored.sort(key=lambda row: (-row[0], row[1].lower()))
        rows = []
        for _score, label, callback in scored[:80]:
            detail = label.split(":", 1)[0].strip() if ":" in label else "command"
            rows.append((label, detail, callback))
        return rows

    def _quick_workspace_symbol_rows(self, query: str):
        """Provider for Quick Open `#` mode: symbols across workspace roots."""
        roots = [str(r) for r in self.state.workspace.roots]
        if not roots:
            root = getattr(self.state.workspace, "root", None)
            if root is not None:
                roots = [str(root)]
        if not roots:
            return []
        key = tuple(roots)
        if getattr(self, "_quick_symbol_key", None) != key:
            from aura.ui.widgets.workspace_symbols import _SymbolScanWorker

            worker = _SymbolScanWorker(roots)
            worker.run()
            self._quick_symbol_cache = list(worker.symbols)
            self._quick_symbol_key = key
        needle = (query or "").lower()
        rows = []
        base = Path(roots[0])
        for name, kind, path, line, _signature in getattr(self, "_quick_symbol_cache", []):
            if needle and needle not in f"{name} {path}".lower():
                continue
            try:
                rel = Path(path).relative_to(base).as_posix()
            except ValueError:
                rel = path
            rows.append(
                (
                    str(name),
                    f"{kind} \u00b7 {rel}:{line}",
                    lambda p=path, ln=line: self._open_file_at_line(p, ln),
                )
            )
        rows.sort(key=lambda row: row[0].lower())
        return rows[:80]

    def _palette_symbol_rows(self, query: str):
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "_breadcrumb_symbols"):
            return []
        try:
            symbols = list(editor._breadcrumb_symbols())
        except Exception:
            return []
        needle = (query or "").lower()
        rows = []
        for name, line, kind in symbols[:80]:
            if needle and needle not in str(name).lower():
                continue
            rows.append(
                (
                    str(name),
                    f"{kind}  ·  line {int(line)}",
                    lambda ln=int(line), p=editor.path, ed=editor: (
                        self._open_file_at_line(p, ln) if p else ed.goto_line(ln)
                    ),
                )
            )
        return rows

    def _go_to_symbol(self) -> None:
        editor = self._active_editor()
        if editor is not None and hasattr(editor, "show_symbol_menu"):
            editor.show_symbol_menu()
