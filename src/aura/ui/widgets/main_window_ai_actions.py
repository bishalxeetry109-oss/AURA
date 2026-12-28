"""AI editor action handlers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.core.editor_context import (
    CHAT_ACTIONS,
    build_chat_context,
    build_workspace_edit_prompt,
)
from aura.services.editor_agent_service import InlineEditProposal
from aura.ui.qt import QInputDialog, QMessageBox
from aura.ui.widgets.diff_review import ChangeSetReviewDialog, DiffReviewDialog
from aura.ui.widgets.editor_tabs import EditorTabs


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

    def _on_editor_ai_action(self, action: str, file_path: str, code: str) -> None:
        if action == "multi_file":
            self._start_multi_file_edit()
            return
        if action == "diagnostics":
            diagnostics = self._lsp_diagnostics_text() or ""
            if not diagnostics.strip():
                self.statusBar().showMessage("No diagnostics for the active file", 2500)
                return
            self._select_workspace("agent")
            name = Path(file_path).name if file_path else "Active file"
            self.chat_panel.attach_context(f"Diagnostics — {name}", diagnostics[:20000])
            self.chat_panel.set_prefilled_prompt(
                f"Explain the diagnostics in {name} and suggest a safe, read-only correction plan.",
                auto_send=False,
            )
            self.chat_panel.input.setFocus()
            return
        self._select_workspace("agent")
        editor, context = self._current_editor_context()
        if context is None and file_path:
            label = Path(file_path).name if file_path else "Selection"
            self.chat_panel.attach_context(f"{label} ({action})", code[:16000])
            self.chat_panel.set_prefilled_prompt(self._editor_action_prompt(action, label), auto_send=False)
            self.chat_panel.input.setFocus()
            return
        if context is not None:
            label = Path(context.path).name if context.path else "Selection"
            self.chat_panel.attach_context(f"{label} ({action})", build_chat_context(context)[:20000])
            if not context.path and code:
                self.chat_panel.attach_context("Selection", code[:16000])
        else:
            label = Path(file_path).name if file_path else "Selection"
            self.chat_panel.attach_context(f"{label} ({action})", code[:16000])
        action_map = {
            "explain": "explain_selection",
            "review": "review_current_file",
            "refactor": "refactor_selection",
            "docs": "add_documentation",
            "fix": "fix_error",
            "tests": "generate_tests",
            "optimize": "optimize_function",
            "apply": "propose_fix",
        }
        canonical = action_map.get(action, action)
        if canonical in CHAT_ACTIONS:
            _, prompt = CHAT_ACTIONS[canonical]
        else:
            prompt = self._editor_action_prompt(action, label)
        self.chat_panel.set_prefilled_prompt(prompt, auto_send=False)
        self.chat_panel.input.setFocus()

    def _start_multi_file_edit(self) -> None:
        editor, context = self._current_editor_context()
        if editor is None or context is None:
            self.statusBar().showMessage("Open a file in the editor first", 3000)
            return
        if self.coordinator.has_active_kilo_task():
            self.statusBar().showMessage("Kilo is busy with another task; wait or cancel it first", 5000)
            return
        instruction, ok = QInputDialog.getText(
            self,
            "Multi-file edit with Kilo",
            "Describe the change to apply across the workspace:",
        )
        if not ok or not instruction.strip():
            return
        prompt = build_workspace_edit_prompt(instruction, context)
        self._select_workspace("agent")
        self.chat_panel.attach_context(
            f"Editor context: {Path(context.path).name if context.path else 'Untitled'}",
            build_chat_context(context)[:20000],
        )
        self.chat_panel.set_prefilled_prompt(prompt, auto_send=True)
        self.statusBar().showMessage("Sent multi-file edit request to Kilo", 3000)

    @staticmethod
    def _editor_action_prompt(action: str, label: str) -> str:
        prompts = {
            "explain": f"Explain how `{label}` works, including key control flow, inputs, and side effects.",
            "review": f"Review `{label}` for bugs, edge cases, security issues, and maintainability improvements.",
            "refactor": f"Propose a clean, safer refactor for `{label}` without changing its public behavior.",
            "docs": f"Generate clear docstrings and inline documentation for `{label}`.",
            "fix": f"Fix the current error in `{label}` using the attached diagnostics.",
            "tests": f"Generate focused unit tests for `{label}`.",
            "optimize": f"Optimize `{label}` without changing behavior.",
            "multi_file": "Apply the requested multi-file edit for the workspace.",
        }
        return prompts.get(action, f"Analyze `{label}`:")

    def _trigger_editor_action(self, action: str) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file in the editor first", 3000)
            return
        code = editor.selected_or_all_text()
        if not code.strip():
            self.statusBar().showMessage("Current file is empty", 3000)
            return
        self._on_editor_ai_action(action, str(editor.path or ""), code)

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

    def _generate_commit_message(self, diff_text: str) -> None:
        """Generate a commit message from the diff via the configured model."""
        started, error = self.ai_assistant_service.generate_commit_message(
            diff_text,
            self._on_commit_message_done,
            self._on_commit_message_failed,
        )
        if not started:
            self.statusBar().showMessage(error or "Commit message unavailable", 4000)
            return
        self.git_panel.ai_msg_btn.setEnabled(False)
        self.statusBar().showMessage("Generating commit message\u2026", 2500)

    def _on_commit_message_done(self, message: str) -> None:
        self.git_panel.ai_msg_btn.setEnabled(True)
        stripped = message.strip().strip('"')
        if not stripped:
            self.statusBar().showMessage("Model returned an empty message", 4000)
            return
        self.git_panel.commit_input.setText(stripped.splitlines()[0][:100])
        self.statusBar().showMessage("Commit message generated", 3000)

    def _on_commit_message_failed(self, err: str) -> None:
        self.git_panel.ai_msg_btn.setEnabled(True)
        self.statusBar().showMessage(f"Commit message failed: {err}", 5000)

    def _on_inline_edit(self, instruction: str, code: str) -> None:
        """Run Ctrl+K through the real Kilo ACP agent and show a hunk review."""
        group = self.sender()
        editor = group.current_editor() if isinstance(group, EditorTabs) else None
        if editor is None:
            editor = self.editor_tabs.current_editor() or (
                self.editor_tabs_b.current_editor() if hasattr(self, "editor_tabs_b") else None
            )
        if editor is None:
            self.statusBar().showMessage("Open a file in the editor first", 3000)
            return
        if self.coordinator.has_active_kilo_task():
            self.statusBar().showMessage("Kilo is busy with another task; wait or cancel it first", 5000)
            return
        self._inline_edit_editor = editor
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        has_selection = bool(str(editor.get_selected_text() or "").strip())
        scope = "selection" if has_selection else "function"
        started, error = self.editor_agent_service.request_inline_edit(
            editor,
            instruction,
            scope=scope,
            workspace_root=root,
        )
        if not started:
            self.statusBar().showMessage(error or "AI edit unavailable", 5000)
            return
        self.statusBar().showMessage("Kilo is drafting a read-only proposal\u2026", 3000)

    def _on_ai_edit_proposal(self, proposal: object) -> None:
        if not isinstance(proposal, InlineEditProposal):
            return
        editor = self._inline_edit_editor or self._active_editor()
        if editor is None:
            self.statusBar().showMessage("The target editor is no longer open", 4000)
            return
        if not proposal.changed:
            self.statusBar().showMessage("Kilo returned the same code; no proposal changes", 4000)
            return
        self._inline_edit_proposal = proposal
        root = self.state.workspace.root
        service = self.change_proposal_service
        if root is None or service is None:
            self.statusBar().showMessage(
                "Proposal review requires an open workspace and proposal service", 5000
            )
            return
        try:
            raw_path = Path(proposal.path)
            relative = (
                raw_path.resolve().relative_to(Path(root).resolve()).as_posix()
                if raw_path.is_absolute()
                else raw_path.as_posix()
            )
            change = service.create_proposal(
                root,
                relative,
                proposal.original,
                proposal.proposed,
                summary=proposal.instruction or f"Proposed change to {relative}",
                instruction=proposal.instruction,
                task_id=proposal.task_id,
            )
        except Exception as exc:
            self.statusBar().showMessage(f"Proposal blocked: {exc}", 6000)
            return
        if change.state.value == "invalidated":
            self.statusBar().showMessage(
                f"Proposal invalidated: {change.invalidation_reason}", 6000
            )
        dialog = DiffReviewDialog(
            self,
            title="Review agent change proposal",
            path=change.file_path,
            original=change.original_content,
            proposed=change.proposed_content,
            tokens=self._tokens,
            target_label=str((proposal.context or {}).get("label", proposal.scope)),
            read_only=True,
            proposal=change,
            proposal_service=service,
            on_before_apply=lambda: self._prepare_proposal_apply(change),
            on_after_file_change=self._after_proposal_file_change,
        )
        dialog.rejected.connect(lambda: self.statusBar().showMessage("Proposal review closed", 3000))
        self._diff_review_dialog = dialog
        dialog.show()
        dialog.raise_()
        self.statusBar().showMessage(
            "Proposal ready for review; approval never writes. Apply is a separate explicit action",
            4000,
        )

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
        self._change_set_dialog = dialog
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

    def _on_inline_edit_done(self, new_code: str) -> None:
        editor = getattr(self, "_inline_edit_editor", None)
        if editor is None:
            return
        target_path = str(getattr(editor, "path", "") or "")
        if target_path and self.coordinator.is_locked(target_path):
            self.statusBar().showMessage(
                "AI edit blocked: the file is locked by an active agent task", 5000
            )
            return
        if not new_code.strip():
            self.statusBar().showMessage("AI edit: model returned nothing", 4000)
            return
        editor.show_inline_diff(new_code)
        self.statusBar().showMessage("AI edit ready \u2014 Accept or Reject in the editor", 4000)

    def _on_inline_edit_failed(self, err: str) -> None:
        self._inline_edit_proposal = None
        self.statusBar().showMessage(err if str(err).startswith("AI edit") else f"AI edit failed: {err}", 5000)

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
