"""Capability-aware default local model selection and missing-model handling."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.chat_panel import ChatPanel


def test_missing_ollama_model_reports_missing(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = ChatPanel(app_state)
    started: list[tuple] = []
    monkeypatch.setattr(panel, "_start_kilo_task", lambda *a, **k: started.append(a))
    status = SimpleNamespace(available=True, version="test", error="")
    panel._kilo_ollama_probe_payload = ("hello", status, "hello", None)

    panel._on_ollama_probe_done("missing:1b", ["qwen2.5-coder:3b"])

    assert started == []
    assert panel.input.toPlainText() == "hello"
    panel.close()


