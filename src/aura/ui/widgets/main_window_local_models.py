"""Local model status handlers for the main window."""
from __future__ import annotations

from aura.ui.qt import QMessageBox


class MainWindowLocalModelsMixin:
    def _on_local_model_selected(self, model_name: str) -> None:
        cfg = self.state.config_service.config
        if cfg.ai.local_only and cfg.ai.provider not in ("ollama", "ollama_v1"):
            QMessageBox.warning(
                self,
                "Local-only mode",
                "Local-only mode is enabled. Switch provider to Ollama before selecting a local model.",
            )
            return
        previous_provider = cfg.ai.provider
        cfg.ai.provider = "ollama"
        if previous_provider not in ("ollama", "ollama_v1"):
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

