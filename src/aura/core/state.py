"""Central application state container."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

from aura.ai.model_manager import ModelManager
from aura.ai.usage_tracker import UsageTracker
from aura.core.config import ConfigService
from aura.core.events import EventBus
from aura.core.process_supervisor import ProcessSupervisor
from aura.core.workspace import WorkspaceManager
from aura.storage.db import Storage


@dataclass
class AppState:
    config_service: ConfigService = field(default_factory=ConfigService)
    events: EventBus = field(default_factory=EventBus)
    workspace: WorkspaceManager = field(default_factory=WorkspaceManager)
    storage: Storage = field(default_factory=Storage)
    process_supervisor: ProcessSupervisor = field(default_factory=ProcessSupervisor)
    model_manager: ModelManager | None = None
    usage_tracker: UsageTracker | None = None
    agent_coordinator: Any = None
    controller: Any = None

    def initialize(self) -> None:
        if self.agent_coordinator is None:
            from aura.services.agent_coordinator import AgentCoordinator

            self.agent_coordinator = AgentCoordinator()
        cfg = self.config_service.load()
        self.model_manager = ModelManager(cfg)
        self.usage_tracker = UsageTracker(
            self.model_manager,
            self.storage,
            budget_usd=cfg.ai.session_budget_usd,
        )
        # Ollama discovery is a network probe with a multi-second timeout;
        # run it off the startup path so the window can paint first.
        threading.Thread(
            target=self._auto_configure_ollama,
            args=(cfg,),
            daemon=True,
            name="ollama-autoconfig",
        ).start()

    def _auto_configure_ollama(self, cfg) -> None:
        """Use an installed local Ollama model when config still points to a missing default."""
        if cfg.ai.provider != "ollama" or not self.model_manager:
            return
        if (cfg.ai.model_name or "").strip() not in ("", "qwen2.5-coder:3b"):
            return
        try:
            from aura.integrations.ollama_runtime import OllamaRuntimeManager

            mgr = OllamaRuntimeManager(base_url=cfg.ai.base_url or "http://127.0.0.1:11434")
            installed = mgr.list_models()
        except Exception:
            return
        names = [
            str(m.get("name") or m.get("model") or "")
            for m in installed
            if isinstance(m, dict) and (m.get("name") or m.get("model"))
        ]
        if not names:
            return
        suggested = self.model_manager.suggest_ollama_model(names)
        if not suggested:
            return
        cfg.ai.base_url = cfg.ai.base_url or "http://127.0.0.1:11434"
        cfg.ai.model_name = suggested
        cfg.ai.model_path = suggested
        self.config_service.save()

