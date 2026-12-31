"""AI editor action handlers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import QMessageBox


class MainWindowAIActionsMixin:
    def _on_git_ai_review(self, diff: str) -> None:
        self._select_workspace("agent")
        self.chat_panel.attach_context("Git Diff (working tree)", diff)
        self.chat_panel.set_prefilled_prompt(
            "Review the uncommitted changes in this repository for bugs, edge cases, "
            "security issues, and maintainability improvements. Summarize each change "
            "and list concrete issues with file references.",
            auto_send=True,
        )
        self.statusBar().showMessage("Sent working-tree diff for AI review", 3000)

    def _open_git_diff_tab(self, path: str, staged: bool) -> None:
        """Open a file's staged/worktree diff as a read-only editor tab."""
        diff_text = self.git_panel.diff_text(path, staged)
        if not diff_text.strip():
            self.statusBar().showMessage("No diff for that file", 3000)
            return
        name = Path(path).name
        label = "Staged" if staged else "Working Tree"
        root = self.git_panel._cwd  # noqa: SLF001
        icon_path = str(Path(root) / path) if root else path
        key = f"{icon_path}|{'s' if staged else 'w'}"
        self.editor_tabs.open_diff(key, f"{name} ({label})", diff_text, icon_path)
        self._select_workspace("editor")

    def _on_chat_run_checks(self) -> None:
        """Run the default check preset internally from the chat follow-up chip."""
        if not self.checks_panel.run_command("npx tsc --noEmit"):
            self.statusBar().showMessage("No workspace open for checks", 3000)
        else:
            self.statusBar().showMessage("Checks running", 3000)

    def _on_checks_fix_requested(self, diagnostics_text: str) -> None:
        self._select_workspace("agent")
        self.chat_panel.attach_context("Diagnostics", diagnostics_text[:16000])
        self.chat_panel.set_prefilled_prompt(
            "Fix the diagnostics attached from the last check run. Address each "
            "reported error with minimal, targeted changes and keep existing "
            "behavior intact.",
            auto_send=True,
        )
        self.statusBar().showMessage("Sent diagnostics for AI fix", 3000)

    def _on_agent_activity(self, phase: str, title: str, detail: str) -> None:
        if phase == "start":
            self._select_workspace("agent")
            self.activity_panel.start_task(title)
        else:
            self.activity_panel.add(title, detail, phase)
        self._set_agent_status(self.chat_panel.status_label.text())

    def _refresh_open_editors(self) -> None:
        """Reload clean tabs after an agent may have changed files externally."""
        for path in self.editor_tabs.open_paths():
            self._sync_external_change(path)

    def _prepare_proposal_apply(self, change) -> tuple[bool, str]:
        target = str(Path(change.workspace_root) / change.file_path)
        for group in self._editor_groups():
            editor = group.editor_for_path(target)
            if editor is None or not editor.is_dirty():
                continue
            answer = QMessageBox.question(
                self,
                "Unsaved Editor Buffer",
                (
                    f"{Path(target).name} has unsaved changes. Save them before applying "
                    "the approved proposal?"
                ),
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Save:
                return (
                    False,
                    "unsaved editor buffer must be saved or closed before applying",
                )
            if not group.save_editor(editor):
                return False, "could not save the unsaved editor buffer"
            if editor.is_dirty():
                return False, "unsaved editor buffer is still dirty"
        return True, ""

    def _after_proposal_file_change(self, path: str, action: str) -> None:
        for group in self._editor_groups():
            try:
                group.handle_external_change(path)
            except Exception:
                pass
        try:
            self._on_workspace_files_changed([path])
        except Exception:
            pass
        label = "rolled back" if action == "rollback" else "applied"
        self.statusBar().showMessage(f"Proposal change {label}: {Path(path).name}", 4000)

    def open_change_set_review(self, change_set):
        """Open the controlled multi-file review dialog for a change set."""
        service = self.change_set_service
        if service is None:
            self.statusBar().showMessage("Change set service is unavailable", 5000)
            return None
        from aura.ui.widgets.diff_review import ChangeSetReviewDialog

        dialog = ChangeSetReviewDialog(
            self,
            title="Review change set",
            change_set=change_set,
            change_set_service=service,
            tokens=self._tokens,
            on_before_apply=lambda: self._prepare_change_set_apply(change_set),
            on_after_file_change=self._after_change_set_file_change,
            on_state_changed=lambda change_set_id: self.chat_panel.refresh_change_set_status(
                change_set_id
            ),
        )
        dialog.show()
        dialog.raise_()
        self.statusBar().showMessage(
            "Change set ready for review; approval never writes. Apply is a separate action",
            4000,
        )
        return dialog

    def _prepare_change_set_apply(self, change_set) -> tuple[bool, str]:
        dirty_editors = []
        seen: set[str] = set()
        for item in change_set.included_files:
            target = str(Path(change_set.workspace_root) / item.file_path)
            if target in seen:
                continue
            seen.add(target)
            for group in self._editor_groups():
                editor = group.editor_for_path(target)
                if editor is not None and editor.is_dirty():
                    dirty_editors.append((group, editor, target))
        if not dirty_editors:
            return True, ""
        names = ", ".join(sorted({Path(path).name for _g, _e, path in dirty_editors}))
        answer = QMessageBox.question(
            self,
            "Unsaved Editor Buffers",
            (
                "These files have unsaved editor buffers: "
                f"{names}. Save all of them before applying the change set?"
            ),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Save:
            return (
                False,
                f"unsaved editor buffers must be saved or closed before applying: {names}",
            )
        for group, editor, path in dirty_editors:
            if not group.save_editor(editor):
                return False, f"could not save unsaved editor buffer: {Path(path).name}"
            if editor.is_dirty():
                return False, f"unsaved editor buffer is still dirty: {Path(path).name}"
        return True, ""

    def _after_change_set_file_change(self, path: str, action: str) -> None:
        for group in self._editor_groups():
            try:
                group.handle_external_change(path)
            except Exception:
                pass
        try:
            self._on_workspace_files_changed([path])
        except Exception:
            pass
        label = "rolled back" if action == "rollback" else "applied"
        self.statusBar().showMessage(f"Change set file {label}: {Path(path).name}", 4000)

    def _show_changes_dock(self) -> None:
        """Agent changes run internally; surfaces a lightweight status note."""
        self.statusBar().showMessage("Agent changes recorded - see Git for the working tree", 4000)

    def _refresh_agent_files(self, records: object) -> None:
        if not isinstance(records, list):
            return
        root = self.state.workspace.root
        if root is None:
            return
        preserved: list[str] = []
        for record in records:
            path = str(root / record.file_path)
            if record.change_type == "deleted":
                self._sync_external_delete(path)
                continue
            for group in self._editor_groups():
                open_editor = group.editor_for_path(path)
                if open_editor is not None and open_editor.is_dirty():
                    preserved.append(Path(path).name)
                    break
            self._sync_external_change(path)
        if preserved:
            self.statusBar().showMessage(
                f"Kept unsaved editor buffers for agent-changed files: {', '.join(sorted(set(preserved)))}",
                6000,
            )

    # -- layout helpers ------------------------------------------------
