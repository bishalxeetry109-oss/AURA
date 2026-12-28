"""Automation scheduler and local model status handlers for the main window."""
from __future__ import annotations

from aura.ai.model_capabilities import (
    CAP_TOOL_CALL_UNSUPPORTED,
    CAP_TOOL_CALL_VERIFIED,
    CAP_TOOL_SELECTION_UNRELIABLE,
    CAP_VERIFICATION_FAILED,
    ModelCapabilityStore,
    resolve_capability_state,
)
from aura.ui.qt import QMessageBox


class MainWindowAutomationMixin:
    def _start_automation_scheduler(self) -> None:
        self.automation_service.start_scheduler(self.automation_panel.run_due_schedules)

    def _poll_automation_schedules(self) -> None:
        if self.automation_service.is_running:
            return
        self.automation_panel.run_due_schedules()

    def _run_automation_workflow(self, workflow) -> None:
        started = self.automation_service.run_workflow(
            self.automation_panel.engine, workflow
        )
        if not started:
            self.automation_panel.handle_run_finished(None)
            return
        self.output_panel.log(f"Automation started: {workflow.name}", "Automation")

    def _on_automation_busy(self) -> None:
        self.statusBar().showMessage("An automation is already running", 3000)

    def _on_automation_finished(self, run) -> None:
        self.automation_panel.handle_run_finished(run)
        status = getattr(run, "status", None)
        name = getattr(run, "workflow_name", "workflow")
        summary = getattr(run, "summary", "finished")
        self.output_panel.log(f"Automation finished: {name} — {summary}", "Automation")
        self.statusBar().showMessage(f"Automation: {summary}", 5000)
        outcome = "done" if str(getattr(status, "value", status)) == "completed" else "fail"
        self.activity_panel.add("Automation", summary, outcome)

    def _on_automation_failed(self, message: str) -> None:
        self.automation_panel.handle_run_finished(None)
        self.output_panel.log(f"Automation failed: {message}", "Error")
        self.statusBar().showMessage("Automation failed", 5000)
        self.activity_panel.add("Automation failed", message, "fail")

    def _on_local_model_selected(self, model_name: str) -> None:
        cfg = self.state.config_service.config
        if cfg.ai.local_only and cfg.ai.provider not in ("ollama", "ollama_v1", "llamacpp", "openai_compatible"):
            QMessageBox.warning(
                self,
                "Local-only mode",
                "Local-only mode is enabled. Switch provider to Ollama before selecting a local model.",
            )
            return
        cap = ModelCapabilityStore().get(model_name, "ollama")
        state = resolve_capability_state(cap)
        if state in {
            CAP_TOOL_CALL_UNSUPPORTED,
            CAP_TOOL_SELECTION_UNRELIABLE,
            CAP_VERIFICATION_FAILED,
        }:
            reason = cap.failure_reason or cap.tool_call_detail or "unknown"
            answer = QMessageBox.warning(
                self,
                "Model tool-calling not validated",
                f"'{model_name}' is not verified for structured tool calling.\n\n"
                f"State: {state}\nReason: {reason}\n\n"
                "This model may not work reliably as a coding agent. Select it anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        elif state != CAP_TOOL_CALL_VERIFIED:
            # Unvalidated is not a failure: keep the flow unblocked and surface
            # the caveat in the status bar instead of a blocking modal.
            self.statusBar().showMessage(
                f"'{model_name}' is not verified for tool calling ({state}). "
                "Use 'Verify agent' in Local Models.",
                6000,
            )
        previous_provider = cfg.ai.provider
        cfg.ai.provider = "ollama"
        if previous_provider not in ("ollama", "ollama_v1", "llamacpp"):
            cfg.ai.base_url = "http://127.0.0.1:11434"
        else:
            cfg.ai.base_url = cfg.ai.base_url or "http://127.0.0.1:11434"
        cfg.ai.model_name = model_name
        cfg.ai.model_path = model_name
        self.state.config_service.save()
        self._apply_settings()
        self.state.initialize()
        self._apply_settings()
        self.settings_workspace.load_config(self.state.config_service.config)
        self.model_label.setText(self._model_status_text())
        self.statusBar().showMessage(f"Local model selected: {model_name}", 5000)

    def _on_local_models_status(self, message: str) -> None:
        if message.startswith("role:"):
            _, role, model = message.split(":", 2)
            self._assign_model_role(role, model)
            return
        if message.startswith("model:"):
            return
        self.statusBar().showMessage(message, 5000)

    def _on_local_base_url_changed(self, base_url: str) -> None:
        cfg = self.state.config_service.config
        cfg.ai.base_url = base_url
        self.state.config_service.save()
        self.state.initialize()
        self.chat_panel.refresh_runtime_state()
        self.settings_workspace.load_config(cfg)
        self.statusBar().showMessage(f"Ollama URL updated: {base_url}", 4000)
        self._check_provider_health()

    def _assign_model_role(self, role: str, model_name: str) -> None:
        cfg = self.state.config_service.config
        attr = {
            "coding_agent": "role_coding_agent",
            "fast_assistant": "role_fast_assistant",
            "code_review": "role_code_review",
            "prompt_enhancement": "role_prompt_enhancement",
            "documentation": "role_documentation",
        }.get(role)
        if not attr:
            return
        setattr(cfg.ai, attr, model_name)
        self.state.config_service.save()
        self.settings_workspace.load_config(cfg)
        self.statusBar().showMessage(f"Assigned {model_name} to {role}", 5000)

    def _cleanup_automation_worker(self) -> None:
        # Kept for backward compatibility; the service owns worker cleanup.
        return
