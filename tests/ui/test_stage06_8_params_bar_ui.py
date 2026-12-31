"""Stage 06.8 — runtime parameter bar writes real Kilo config values."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_config import KiloConfigManager
from aura.ui.widgets.chat_panel import ChatPanel


def _panel(qapp, app_state) -> ChatPanel:
    panel = ChatPanel(app_state)
    panel._start_kilo_discovery = lambda: None
    return panel


def test_ensure_local_ollama_writes_temperature(tmp_path: Path) -> None:
    manager = KiloConfigManager(tmp_path / ".kilocode" / "kilo.json")
    manager.ensure_local_ollama(model="qwen2.5-coder:3b", temperature=0.4)
    data = manager.load()
    entry = data["provider"]["ollama"]["models"]["qwen2.5-coder:3b"]
    assert entry["options"]["temperature"] == 0.4


def test_params_bar_controls_persist_and_show_in_kilo_mode(
    qapp, app_state
) -> None:
    panel = _panel(qapp, app_state)
    panel._enter_kilo_mode()
    assert panel.params_btn.isHidden() is False

    panel.temp_spin.setValue(0.6)
    panel.ctx_combo.setCurrentIndex(panel.ctx_combo.findData(65536))
    panel.keep_alive_combo.setCurrentIndex(panel.keep_alive_combo.findData("1h"))

    ai = panel.state.config_service.config.ai
    assert ai.temperature == 0.6
    assert ai.ollama_context_tokens == 65536
    assert ai.ollama_keep_alive == "1h"
    panel.deleteLater()
