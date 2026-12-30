"""Regression tests for the throttled Ollama keep-alive on the chat send path."""
from __future__ import annotations

import time

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

import aura.ui.widgets.chat_panel_ollama as chat_panel_ollama
from aura.ui.widgets.chat_panel import ChatPanel


def test_keep_alive_is_throttled_and_runs_on_a_background_thread(
    qapp, app_state, monkeypatch
) -> None:
    panel = ChatPanel(app_state)
    started: list[str] = []

    class _InlineThread:
        def __init__(self, target=None, args=(), daemon=None, name=None):
            self._target = target
            self._args = args

        def start(self) -> None:
            self._target(*self._args)

    monkeypatch.setattr(chat_panel_ollama.threading, "Thread", _InlineThread)
    monkeypatch.setattr(panel, "_ollama_keep_alive", lambda model: started.append(model))

    panel._request_ollama_keep_alive("qwen2.5-coder:7b")
    panel._request_ollama_keep_alive("qwen2.5-coder:7b")
    assert started == ["qwen2.5-coder:7b"]

    model = "qwen2.5-coder:7b"
    panel._kilo_ollama_keep_alive_at[model] = (
        time.monotonic() - chat_panel_ollama._OLLAMA_KEEP_ALIVE_TTL_SECONDS - 1.0
    )
    panel._request_ollama_keep_alive(model)
    assert started == [model, model]
    panel.close()
