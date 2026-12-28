"""Kilo mode exposes the persisted local runtime parameters."""
from __future__ import annotations

import json

try:
    import PySide6  # noqa: F401
except Exception:
    import pytest

    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_cli import KiloStatus
from aura.ui.widgets.chat_panel import ChatPanel


def test_kilo_mode_exposes_and_persists_runtime_parameters(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel._kilo_discovery_status = KiloStatus(False, error="test")
    panel._enter_kilo_mode()

    assert panel.params_btn.isHidden() is False
    assert panel.tools_enabled_chk.isHidden() is True
    panel.params_btn.setChecked(True)
    assert panel._params_bar.isHidden() is False

    ai = app_state.config_service.config.ai
    ai.temperature = 0.2
    ai.top_p = 1.0
    ai.ollama_context_tokens = 16384
    ai.ollama_keep_alive = "1h"
    panel.refresh_runtime_state()

    panel.temp_spin.setValue(0.7)
    panel.top_p_spin.setValue(0.8)
    panel.ctx_combo.setCurrentIndex(panel.ctx_combo.findData(65536))
    panel.keep_alive_combo.setCurrentIndex(panel.keep_alive_combo.findData("30m"))

    assert ai.temperature == 0.7
    assert ai.top_p == 0.8
    assert ai.ollama_context_tokens == 65536
    assert ai.ollama_keep_alive == "30m"
    saved = json.loads(app_state.config_service.path.read_text(encoding="utf-8"))
    assert saved["ai"]["temperature"] == 0.7
    assert saved["ai"]["top_p"] == 0.8
    assert saved["ai"]["ollama_context_tokens"] == 65536
    assert saved["ai"]["ollama_keep_alive"] == "30m"
    assert panel.budget_chip.toolTip().count("16,384") == 0

    assert panel.lean_tools_chk.isHidden() is False
    panel.lean_tools_chk.setChecked(True)
    assert ai.lean_local_tools is True
    saved = json.loads(app_state.config_service.path.read_text(encoding="utf-8"))
    assert saved["ai"]["lean_local_tools"] is True
    assert set(panel._kilo_mcp_read_only_tools()) == {
        "kali-ide-context_ide_read_file",
        "kali-ide-context_ide_list_files",
        "kali-ide-context_ide_search_code",
        "kali-ide-context_ide_git_diff",
        "kali-ide-context_ide_git_status",
        "kali-ide-proposals_ide_propose_edit",
        "kali-ide-proposals_ide_propose_file",
        "kali-ide-proposals_ide_propose_delete",
        "kali-ide-proposals_ide_propose_rename",
        "kali-ide-proposals_ide_list_proposals",
    }


def test_kilo_config_writes_top_p(tmp_path) -> None:
    from aura.integrations.kilo_config import KiloConfigManager

    manager = KiloConfigManager(tmp_path / ".kilocode" / "kilo.json")
    manager.ensure_local_ollama(model="qwen2.5-coder:3b", temperature=0.4, top_p=0.75)
    data = manager.load()
    entry = data["provider"]["ollama"]["models"]["qwen2.5-coder:3b"]
    assert entry["options"]["temperature"] == 0.4
    assert entry["options"]["top_p"] == 0.75
