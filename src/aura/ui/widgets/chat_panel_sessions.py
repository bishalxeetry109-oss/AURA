"""ChatPanel session/registry mixin: ACP session registration and recovery controls."""
from __future__ import annotations

from aura.ui.qt import QMessageBox


class ChatPanelSessionRegistryMixin:
    def _acp_session_registry(self):
        registry = getattr(self.state, "acp_session_registry", None)
        if registry is None:
            from aura.core.acp_session_registry import LiveACPSessionRegistry

            registry = LiveACPSessionRegistry()
            self.state.acp_session_registry = registry
        return registry

    def _register_kilo_session(self, worker, root, selected_model: str = "") -> None:
        try:
            registry = self._acp_session_registry()
            client = getattr(worker, "client", None)
            process = getattr(client, "process", None)
            pid = int(getattr(process, "pid", 0) or 0)
            registration = registry.register_session(
                workspace_root=root,
                task_id=str(getattr(self, "_kilo_task_id", "") or ""),
                conversation_id=str(getattr(self, "_ide_session_id", "") or ""),
                process_id=pid,
                worker_id=str(id(worker)),
                model=selected_model or self._kilo_model_id(),
                acp_session_id=str(getattr(self, "_kilo_session_id", "") or ""),
            )
            if pid:
                registry.confirm_process(registration.registration_id, pid)
            self._kilo_registration_id = registration.registration_id
            self._kilo_execution_generation = registration.execution_generation
        except Exception:
            pass

    def _record_kilo_registry_event(self, event_type: str, event=None) -> None:
        registration_id = str(getattr(self, "_kilo_registration_id", "") or "")
        if not registration_id:
            return
        try:
            registry = self._acp_session_registry()
            registration = registry.get(registration_id)
            if registration is None:
                return
            accepted, _reason = registry.record_event(
                registration_id,
                event_type,
                task_id=str(getattr(self, "_kilo_task_id", "") or ""),
                workspace_root=str(
                    getattr(self, "_kilo_task_cwd", "")
                    or getattr(self.state.workspace, "root", "")
                    or ""
                ),
                execution_generation=int(
                    getattr(self, "_kilo_execution_generation", 0) or 0
                )
                or registration.execution_generation,
                acp_session_id=str(getattr(event, "session_id", "") or ""),
            )
            if accepted:
                self._kilo_last_registry_event = event_type
        except Exception:
            pass

    def _registry_record_for_task(self, task_id: str):
        try:
            registry = self._acp_session_registry()
            return registry.latest_for_task(str(task_id or ""))
        except Exception:
            return None

    def _show_session_details(self, task_id: str) -> None:
        if not hasattr(self, "state"):
            return
        registration = self._registry_record_for_task(task_id)
        if registration is None:
            return

        text = "\n".join(
            f"{key}: {value}"
            for key, value in registration.to_safe_dict().items()
            if key not in {"process_id"}
        )
        QMessageBox.information(self, "Kilo ACP Session", text)

    def _show_session_event_history(self, task_id: str) -> None:
        if not hasattr(self, "state"):
            return
        registration = self._registry_record_for_task(task_id)
        if registration is None:
            return

        events = self._acp_session_registry().event_history(
            registration.registration_id
        )
        text = "\n".join(
            f"{event.timestamp:.0f} {event.event_type} accepted={event.accepted} "
            f"generation={event.execution_generation} {event.reason}"
            for event in events[-100:]
        ) or "No correlated ACP events recorded."
        QMessageBox.information(self, "Kilo ACP Event History", text)

    def _terminate_registered_session(self, task_id: str) -> bool:
        registration = self._registry_record_for_task(task_id)
        if registration is None:
            return False
        try:
            self._acp_session_registry().invalidate(
                registration.registration_id, "terminated by user"
            )
        except Exception as exc:
            self._set_status(f"Session termination failed: {exc}")
            return False
        self._set_status("ACP session marked terminated")
        return True

    def _show_recovery_details(self, task_id: str) -> None:
        if not hasattr(self, "state"):
            return
        record = self._recovery_record(task_id)
        if record is None:
            return

        QMessageBox.information(self, "Coding Recovery", self._recovery_card_text(record))

    def _revalidate_recovery_workspace(self, task_id: str) -> bool:
        service = getattr(self.state, "coding_recovery_service", None)
        if service is None:
            return False
        ok, message = service.revalidate_workspace(task_id)
        self._set_status(message if ok else f"Recovery: {message}")
        return ok

    def _revalidate_recovery_plan(self, task_id: str) -> bool:
        service = getattr(self.state, "coding_recovery_service", None)
        if service is None:
            return False
        ok, message = service.revalidate_plan_scope(task_id)
        self._set_status(message if ok else f"Recovery: {message}")
        return ok

    def _resume_coding_analysis(self, task_id: str) -> bool:
        service = getattr(self.state, "coding_recovery_service", None)
        if service is None:
            return False
        try:
            registry = self._acp_session_registry()
            ok, message, registration, context = service.prepare_continuation(
                task_id,
                registry,
                actor="user",
                conversation_id=str(getattr(self, "_ide_session_id", "") or ""),
                model=self._kilo_model_id() if hasattr(self, "_kilo_model_id") else "",
            )
        except Exception as exc:
            ok, message, registration, context = False, str(exc), None, None
        self._set_status(message if ok else f"Recovery: {message}")
        if ok:
            if registration is not None:
                self._kilo_registration_id = registration.registration_id
                self._kilo_execution_generation = registration.execution_generation
            self._continuation_context = context or {}
            self._continuation_task_id = task_id
            self._append_html(
                "<pre>[recovery] Prerequisites validated. A new ACP session registration and "
                "bounded continuation context are ready; no model prompt was replayed "
                "automatically. Submit a fresh request to continue.</pre>"
            )
        return ok

    def _regenerate_recovery_plan(self, task_id: str) -> None:
        record = self._recovery_record(task_id)
        title = str(getattr(record, "title", "") or task_id)
        prompt = (
            "Create a fresh implementation plan for the recovered task "
            f"\"{title}\". Re-inspect the current workspace first, do not reuse "
            "stale plan assumptions, and return a bounded file-level plan."
        )
        self.set_prefilled_prompt(prompt)
        self._set_status("Fresh plan prompt ready in composer")

    def _open_recovery_proposal(self, change_set_id: str) -> None:
        if not hasattr(self, "state"):
            return
        service = self._change_set_service()
        change_set = service.get(change_set_id) if service is not None else None
        if change_set is not None:
            self.change_set_review_requested.emit(change_set)
            return
        getter = getattr(service, "get_recovered", None) if service is not None else None
        if callable(getter) and getter(change_set_id) is not None:
            self._show_change_set_recovery_details(change_set_id)
            self._set_status(
                "Recovered ChangeSet metadata has no executable proposal content; "
                "request a fresh proposal through the normal workflow."
            )

    def _recovered_change_set_text(self, recovered) -> str:
        safe = recovered.to_safe_dict() if hasattr(recovered, "to_safe_dict") else dict(recovered or {})
        files = safe.get("files", []) or []
        paths = ", ".join(
            str(item.get("file_path", ""))
            for item in files[:20]
            if isinstance(item, dict) and item.get("file_path")
        )
        return "\n".join(
            [
                f"ChangeSet: {safe.get('change_set_id', 'unknown')}",
                f"Task: {safe.get('task_id', 'none')}",
                f"Workspace: {safe.get('workspace_root', 'unavailable')}",
                f"Recovery classification: {safe.get('recovery_classification', 'unclassified')}",
                f"Historical state: {safe.get('historical_state') or safe.get('state') or 'unknown'}",
                f"Current review state: {safe.get('state') or 'unknown'}",
                f"Approval: {safe.get('approval_status') or 'unknown'} | "
                f"Historical approval: {safe.get('historical_approval_status') or 'none'}",
                f"Requires fresh approval after restart: {'yes' if safe.get('requires_reapproval') else 'no'}",
                f"Application: {safe.get('application_status') or 'unknown'} | "
                f"Verification: {safe.get('verification_status') or 'unknown'} | "
                f"Rollback: {safe.get('rollback_status') or 'unknown'}",
                f"Transaction: {safe.get('transaction_id') or 'none'}",
                f"Plan: {safe.get('plan_id') or 'none'} revision {safe.get('plan_revision') or 0}",
                f"Files: {paths or 'none'}",
                f"User action: {safe.get('user_action') or 'Inspect recovery metadata.'}",
                "No proposal content, execution authority, session, or file changes were restored.",
            ]
        )

    def _show_change_set_recovery_details(self, change_set_id: str) -> None:
        if not hasattr(self, "state"):
            return
        service = self._change_set_service()
        getter = getattr(service, "get_recovered", None) if service is not None else None
        recovered = getter(change_set_id) if callable(getter) else None
        if recovered is None:
            self._set_status("No recovered ChangeSet metadata is available")
            return

        QMessageBox.information(
            self,
            "Recovered ChangeSet",
            self._recovered_change_set_text(recovered),
        )

    def _request_fresh_proposal(self, change_set_id: str) -> None:
        prompt = (
            "Generate a fresh KALI change proposal for the recovered change set "
            f"{change_set_id}. Re-read the affected files from the current workspace; "
            "do not reuse the stale proposal, and keep the scope bounded."
        )
        self.set_prefilled_prompt(prompt)
        self._set_status(
            "Fresh proposal prompt ready in composer; no stale proposal was applied."
        )

    def _abandon_recovery_task(self, task_id: str) -> bool:
        service = getattr(self.state, "coding_recovery_service", None)
        if service is None:
            return False
        try:
            service.mark_task_abandoned(task_id, actor="user")
        except Exception as exc:
            self._set_status(f"Recovery: {exc}")
            return False
        self._set_status("Coding task marked abandoned")
        return True

    def shutdown_coding_workflow(self) -> None:
        """Persist workflow state and classify interrupted work on app shutdown."""
        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if task_id:
            try:
                task = self._coding_task_service().get(task_id)
                if task is not None and task.state.value not in {
                    "completed",
                    "cancelled",
                    "failed",
                    "rejected",
                    "plan_rejected",
                }:
                    self._cancel_coding_task("application shutdown")
            except Exception:
                pass
        try:
            self._coding_task_service().flush()
        except Exception:
            pass
        try:
            self._coding_plan_service().flush()
        except Exception:
            pass
