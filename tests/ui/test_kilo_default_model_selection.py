"""Default local Kilo model selection avoids slow Qwen3 thinking candidates."""
from __future__ import annotations

try:
    import PySide6  # noqa: F401
except Exception:
    import pytest

    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_cli import KiloStatus
from aura.ui.widgets.chat_panel import ChatPanel


def test_discovery_fallback_skips_qwen3_but_respects_explicit_selection(
    qapp, app_state
) -> None:
    panel = ChatPanel(app_state)
    panel._on_kilo_discovery_complete(
        KiloStatus(True, path="kilo", version="test", acp_supported=True),
        [],
        ["qwen3:4b", "qwen2.5-coder:7b"],
        "",
    )
    assert panel._kilo_model_id().removeprefix("ollama/") == "qwen2.5-coder:7b"
    explicit = panel.kilo_model.findData("qwen3:4b")
    assert explicit >= 0
    panel.kilo_model.setCurrentIndex(explicit)
    assert panel._kilo_model_id() == "qwen3:4b"
    panel.deleteLater()


def test_cpu_only_platform_prefers_small_coder_models(monkeypatch) -> None:
    from aura.core import hardware

    monkeypatch.setattr(hardware, "platform_cpu_only", lambda: True)
    assert (
        ChatPanel._preferred_default_ollama_model(
            ["qwen2.5-coder:7b", "qwen2.5-coder:3b", "qwen2.5-coder:1.5b"]
        )
        == "qwen2.5-coder:3b"
    )


def test_cpu_only_platform_prefers_native_tool_capable_granite(monkeypatch) -> None:
    from aura.core import hardware

    monkeypatch.setattr(hardware, "platform_cpu_only", lambda: True)
    assert (
        ChatPanel._preferred_default_ollama_model(
            ["qwen2.5-coder:3b", "granite4.1:3b", "qwen2.5-coder:1.5b"]
        )
        == "granite4.1:3b"
    )
