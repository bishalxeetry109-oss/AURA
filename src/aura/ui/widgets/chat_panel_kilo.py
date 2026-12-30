"""ChatPanel agent/session mixin: Kilo task runs and session handling."""
from __future__ import annotations

import sqlite3
import time
import uuid
from pathlib import Path

from aura.core.native_change_integrity import check_baseline
from aura.integrations.git import GitAdapter
from aura.integrations.kilo_acp import ACPEvent, ACPOption, PermissionRequest
from aura.storage.db import SessionRecord
from aura.ui.qt import (
    Slot,
)
from aura.ui.widgets.chat_panel_ui import (  # shared helpers
    _esc,
)

_DETACHED_WORKERS: set[object] = set()

# A full-repo hash refresh costs seconds even when nothing changed; keep the
# small symbol/semantic indexes warm long enough to avoid rebuilding them in
# the background on every prompt after a short idle pause.
_CONTEXT_INDEX_TTL_SECONDS = 120.0

# How long a cached /api/tags model list is trusted before re-checking Ollama.

# Minimal IDE toolset for the compact local agent when the lean profile is on.

def _detach_running_worker(worker: object) -> None:
    try:
        worker.setParent(None)
    except RuntimeError:
        return
    _DETACHED_WORKERS.add(worker)

    def _release(w=worker) -> None:
        _DETACHED_WORKERS.discard(w)

    try:
        worker.finished.connect(_release)
        if worker.isFinished():
            _release()
    except (AttributeError, RuntimeError):
        _DETACHED_WORKERS.discard(worker)

class ChatPanelKiloMixin:
    def _trigger_starter(self, kind: str) -> None:
        prompts = {
            "explain_file": (
                "active_file", "Explain how the attached file works, its key abstractions, and any edge cases."
            ),
            "review_diff": (
                "git_diff", "Review the current uncommitted Git diff for bugs, regressions, and missing tests."
            ),
            "run_tests": (
                "workspace", "Inspect the project structure, run the relevant test suite, and diagnose any failures."
            ),
            "refactor_docs": ("active_file", "Suggest clean refactors and add clear docstrings for the attached file."),
            "explain_selection": (
                "editor_context",
                "Explain the selected code in detail. Cover its purpose, control flow, "
                "inputs, outputs, side effects, and assumptions.",
            ),
            "refactor_selection": (
                "editor_context",
                "Refactor the selected code for clarity, safety, and maintainability without "
                "changing its public behavior. Show the replacement.",
            ),
            "fix_error": (
                "diagnostics",
                "Diagnose the current editor diagnostics using the attached surrounding "
                "code, then propose a minimal fix.",
            ),
            "generate_tests": (
                "editor_context",
                "Generate focused unit tests for the attached editor context using the "
                "project's test framework.",
            ),
            "review_current_file": (
                "editor_context",
                "Review the current file for correctness bugs, edge cases, security issues, "
                "and maintainability problems. Reference concrete lines.",
            ),
            "add_documentation": (
                "editor_context",
                "Add clear docstrings and documentation for the attached editor context "
                "without changing runtime behavior.",
            ),
            "optimize_function": (
                "editor_context",
                "Optimize the current function for performance and allocation pressure "
                "while preserving behavior.",
            ),
            "propose_fix": (
                "editor_context",
                "Investigate the attached editor context and propose a corrected version "
                "with file/line references and suggested tests. Do not modify files; "
                "return the proposal for review only.",
            ),
        }
        ctx_kind, text = prompts.get(kind, ("", ""))
        if ctx_kind:
            self.context_requested.emit(ctx_kind)
        if text:
            self.input.setPlainText(text)
            self.input.setFocus()
    @Slot(int)
    def _on_runtime_model_changed(self, index: int) -> None:
        if index < 0:
            return
        model_id = str(self.runtime_model_combo.itemData(index) or "").strip()
        if not model_id:
            return
        cfg = getattr(self.state.model_manager, "config", None)
        ai = getattr(cfg, "ai", None)
        if ai is not None and str(getattr(ai, "model_name", "") or "") != model_id:
            ai.model_name = model_id
            ai.model_path = model_id
            self.model_selected.emit(model_id)
        self.status_label.setToolTip(self._active_model_tooltip())
        self._update_placeholder()
    def set_runtime_models(self, models: list[str]) -> None:
        """Populate the quick runtime model switcher without dropping active config."""
        if not hasattr(self, "runtime_model_combo"):
            return
        cfg = getattr(self.state.model_manager, "config", None)
        ai = getattr(cfg, "ai", None)
        active = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
        self.runtime_model_combo.blockSignals(True)
        self.runtime_model_combo.clear()
        seen: set[str] = set()
        if active:
            self.runtime_model_combo.addItem(active, active)
            seen.add(active)
        for m in models:
            clean = str(m).removeprefix("ollama/").strip()
            if clean and clean not in seen:
                seen.add(clean)
                self.runtime_model_combo.addItem(clean, clean)
        if not seen:
            self.runtime_model_combo.addItem("default model", "")
        if active:
            idx = self.runtime_model_combo.findData(active)
            if idx >= 0:
                self.runtime_model_combo.setCurrentIndex(idx)
        self.runtime_model_combo.blockSignals(False)
    def _commit_agent_changes(self) -> None:
        """Stage and commit all agent change-tracker records."""
        root = self.state.workspace.root
        if root is None:
            self._set_status("No workspace open")
            return
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                self._set_status("Not a git repository")
                return
            # Stage all agent-tracked changes
            records = self._change_tracker.list_changes()
            if not records:
                self._set_status("No agent changes to commit")
                return
            paths = [str(root / r.file_path) for r in records if r.file_path]
            if paths:
                git.stage(paths)
            # Commit with a conventional message
            msg = f"chore: agent changes ({len(records)} file(s))"
            short_hash = git.commit(msg)
            self._set_status(f"Committed agent changes: {short_hash}")
            self._refresh_git_strip()
            self.refresh()
            self.changes_changed.emit()
        except Exception as exc:
            self._set_status(f"Commit failed: {exc}")
    def fork_local_session(self) -> None:
        if self.is_running():
            return
        root = self.state.workspace.root
        client = self._kilo_acp_client
        forked_messages = False
        if client is not None and self._kilo_session_id:
            cwd = str(root) if root else str(Path.cwd())
            try:
                forked = client.fork_session(self._kilo_session_id, cwd)
            except Exception as exc:
                self._set_status(f"Fork failed: {exc}")
                return
            new_id = str(forked.get("sessionId") or forked.get("id") or "")
            if new_id:
                self._kilo_session_id = new_id
                forked_messages = True
        storage = getattr(self.state, "storage", None)
        source_id = str(getattr(self, "_ide_session_id", "") or "")
        if storage is not None and source_id:
            try:
                record = storage.load_session(source_id)
            except Exception:
                record = None
            if record is not None:
                clone = SessionRecord(
                    id=f"sess-{uuid.uuid4().hex[:12]}",
                    workspace_root=record.workspace_root,
                    mode=record.mode,
                    messages=[dict(message) for message in (record.messages or [])],
                    updated_at=time.time(),
                    title=f"{record.title or 'Session'} (Fork)",
                )
                try:
                    storage.save_session(clone)
                except Exception as exc:
                    self._set_status(f"Fork failed: {exc}")
                    return
                self._ide_session_id = clone.id
                self._ide_session_root = clone.workspace_root
                self._kilo_task_title = clone.title
                header = getattr(self, "_update_strip", None)
                if callable(header):
                    header()
                self.session_updated.emit(clone.id)
                forked_messages = True
        if not forked_messages:
            self._set_status("Nothing to fork")
            return
        self._set_status(f"Forked session {self._ide_session_id[-8:] or self._kilo_session_id[:8]}")
        self.activity.emit("info", "Session forked", self._ide_session_id or self._kilo_session_id[:8])
    def _is_local_only(self) -> bool:
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        return bool(getattr(ai, "local_only", False))
    @Slot(object)

    @Slot(str)

    @Slot()
    @Slot()
    def _cleanup_kilo_control(self) -> None:
        self._kilo_control_worker = None
    @Slot(object)
    def _dispatch_acp_event(self, event: ACPEvent) -> None:
        """Route ACP events to the GUI thread.

        The panel owns the client, so control calls (session replay, mode
        changes) stream through the same sink as a prompt turn. Permission
        requests are answered via the client's on_permission hook and never
        reach this sink.
        """
        if isinstance(event, PermissionRequest):
            return
        if self._kilo_task_belongs_to_other_workspace():
            return
        event_type = type(event).__name__
        if event_type in {
            "AgentMessageDelta",
            "AgentMessageComplete",
            "ToolCallStart",
            "ToolCallUpdate",
            "ToolCallComplete",
            "ToolFailure",
            "TaskCompleted",
            "TaskCancelled",
            "PlanUpdate",
        }:
            self._record_kilo_registry_event(event_type, event)
        coordinator = getattr(self.state, "agent_coordinator", None)
        if coordinator is not None and self._kilo_task_id:
            try:
                coordinator.note_acp_event(self._kilo_task_id, event)
            except Exception:
                pass
        self.acp_event.emit(event)
    def _resolve_kilo_permission_inline(self, selected_option: ACPOption | None) -> None:
        request = self._pending_kilo_permission
        if request is None:
            return
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self._kilo_approval_bar.setVisible(False)

        selected_id = selected_option.option_id if selected_option is not None else None
        self._kilo_last_permission = (
            f"{selected_option.option_id} ({selected_option.kind})"
            if selected_option is not None
            else "denied/cancelled"
        )
        approved = selected_option is not None and selected_option.kind in {
            "allow_once",
            "allow_always",
        }
        call = request.tool_call or {}
        tool_call_id = str(call.get("toolCallId") or call.get("tool_call_id") or "")
        ledger = getattr(self, "_native_change_ledger", None)
        records = ledger.for_tool_call(tool_call_id) if ledger is not None else []
        change_set_id = getattr(self, "_pending_native_change_set", "") or ""
        self._pending_native_change_set = ""
        service = self._change_set_service()
        if approved and records:
            # The reviewed baseline must still hold right before Kilo writes.
            for record in records:
                ok, why = check_baseline(record)
                if ok:
                    continue
                approved = False
                selected_id = None
                selected_option = None
                self._append_html(
                    "<pre>[change review] Stale proposal rejected: "
                    f"{_esc(why)}. Nothing was written; re-run the request to review fresh content.</pre>"
                )
                if change_set_id and service is not None:
                    try:
                        service.invalidate(change_set_id, why)
                    except Exception:
                        pass
                break
        if approved and records:
            checkpoint_id = self._backup_native_changes(records)
            stamp = time.time()
            for record in records:
                record.approved_at = stamp
                if checkpoint_id:
                    record.backup_checkpoint_id = checkpoint_id
            self._persist_native_ledger()
        worker = self._kilo_worker
        if worker is not None:
            try:
                worker.resolve_permission(request.request_id, selected_id)
            except RuntimeError as exc:
                self._append_html(f"<pre>[permission response error] {_esc(str(exc))}</pre>")
        self._audit_kilo_permission(request, selected_option)
        if change_set_id:
            if approved:
                from aura.core.native_change_review import approve_native_change_set

                approve_native_change_set(
                    service,
                    change_set_id,
                    workspace_root=getattr(self, "_kilo_task_cwd", "")
                    or str(self.state.workspace.root or ""),
                )
            else:
                from aura.core.native_change_review import reject_native_change_set

                reject_native_change_set(service, change_set_id)
        if not approved and records:
            for record in records:
                if record.verification_status == "pending":
                    record.verification_status = "rejected"
            self._persist_native_ledger()
        self.activity.emit(
            "run" if approved else "fail",
            "Kilo permission answered",
            "Approved" if approved else "Denied",
        )
        self._set_status("Kilo running..." if approved else "Kilo permission denied")
    def _ensure_ide_session(self, root: Path, title: str = "") -> str:
        """Backing ``sessions`` row that owns Kilo tasks/audit for this workspace."""
        storage = self.state.storage
        if storage is None:
            return ""
        if (
            self._ide_session_id
            and self._ide_session_root == str(root)
            and storage.load_session(self._ide_session_id) is not None
        ):
            return self._ide_session_id
        record = SessionRecord(
            id=f"sess-{uuid.uuid4().hex[:12]}",
            workspace_root=str(root),
            mode="kilo",
            messages=[],
            updated_at=time.time(),
            title=title or "Kilo chat",
        )
        try:
            storage.save_session(record)
        except (OSError, sqlite3.Error):
            return ""
        self._ide_session_id = record.id
        self._ide_session_root = str(root)
        return record.id
    def _audit_kilo_permission(
        self, request: PermissionRequest, selected_option: ACPOption | None
    ) -> None:
        storage = self.state.storage
        root = Path(self._kilo_task_cwd) if self._kilo_task_cwd else self.state.workspace.root
        session_id = self._ide_session_id or (self._ensure_ide_session(root) if root else "")
        if storage is None or not session_id:
            self._append_html("<pre>[audit] No local storage is configured for this decision.</pre>")
            return
        approved = selected_option is not None and selected_option.kind in {
            "allow_once",
            "allow_always",
        }
        args = {
            "operation": request.operation,
            "tool_call_id": str(request.tool_call.get("toolCallId", "")),
        }
        result = {
            "decision": "approved" if approved else "denied",
            "option_id": selected_option.option_id if selected_option is not None else None,
        }
        try:
            storage.log_audit(session_id, "kilo_permission", args, result, approved)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(f"<pre>[audit error] {_esc(str(exc))}</pre>")

    @Slot(int, str, str)
    def _maybe_title_session(self, session_id: str, *, shown_title: str = "") -> None:
        """Label an untitled session with a short title from the first prompt."""
        session_id = session_id or self._kilo_session_id
        if not session_id or not shown_title:
            return
        storage = self.state.storage
        try:
            existing = (
                storage.get_session_title(session_id)
                if hasattr(storage, "get_session_title")
                else ""
            )
        except Exception:
            existing = ""
        if 4 <= len(existing) <= 80:
            return
        if len(shown_title) < 4 or shown_title.startswith("kilo-session"):
            return
        text = " ".join(shown_title.split())
        if len(text) > 80:
            text = text[:79].rstrip() + "…"
        if len(text) >= 4:
            self._apply_session_title(session_id, text)

    def _execute_active_plan(self) -> None:
        if self.is_running():
            return
        self._set_mode_label("Code")
        self.set_prefilled_prompt(
            "Implement the plan above step by step and verify your edits.",
            auto_send=True,
        )
