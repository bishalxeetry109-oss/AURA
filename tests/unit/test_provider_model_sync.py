"""Ollama-only Kilo model sync and model routing."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.integrations.kilo_config import KiloConfigManager
from aura.ui.widgets.chat_panel_model import ChatPanelModelMixin


def test_ensure_provider_model_registers_model_without_writing_secrets(tmp_path: Path) -> None:
    config_path = tmp_path / "kilo.json"
    manager = KiloConfigManager(config_path)
    change = manager.ensure_provider_model(
        provider_id="openai",
        model="gpt-4o-mini",
        base_url="https://api.openai.com/v1/",
        context=32768,
        output=8192,
        temperature=0.2,
        top_p=0.9,
        tool_call=True,
    )
    assert change.changed is True
    data = json.loads(config_path.read_text(encoding="utf-8"))
    assert data["model"] == "openai/gpt-4o-mini"
    assert "apiKey" not in json.dumps(data)


def test_ensure_provider_model_rejects_invalid_provider_id(tmp_path: Path) -> None:
    manager = KiloConfigManager(tmp_path / "kilo.json")
    with pytest.raises(ValueError):
        manager.ensure_provider_model(provider_id="openai/models", model="gpt-4o-mini")
    with pytest.raises(ValueError):
        manager.ensure_provider_model(provider_id="openai", model="")


class _SelectedPanel(ChatPanelModelMixin):
    def __init__(self, selected: str) -> None:
        self._selected = selected

    def _kilo_model_id(self) -> str:
        return self._selected


def test_single_selected_model_is_used_for_every_mode() -> None:
    assert _SelectedPanel("ollama/qwen2.5-coder:3b")._routed_kilo_model_id() == "ollama/qwen2.5-coder:3b"
    assert _SelectedPanel("qwen2.5-coder:1.5b")._routed_kilo_model_id() == "ollama/qwen2.5-coder:1.5b"
