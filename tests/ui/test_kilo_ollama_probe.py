"""Ollama reachability is re-checked so a dead server fails fast instead of hanging."""
from __future__ import annotations

import time

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets import chat_panel_ollama
from aura.ui.widgets.chat_panel import ChatPanel


def _panel(app_state) -> ChatPanel:
    panel = ChatPanel(app_state)
    panel._start_kilo_discovery = lambda: None
    return panel


def test_unknown_model_needs_probe(qapp, app_state) -> None:
    panel = _panel(app_state)
    assert panel._needs_ollama_probe("qwen2.5-coder:3b") is True
    panel.deleteLater()


def test_fresh_cache_skips_probe(qapp, app_state) -> None:
    panel = _panel(app_state)
    panel._kilo_ollama_model_names = {"qwen2.5-coder:3b"}
    panel._kilo_ollama_probe_at = time.monotonic()
    assert panel._needs_ollama_probe("qwen2.5-coder:3b") is False
    panel.deleteLater()


def test_stale_cache_re_probes(qapp, app_state) -> None:
    panel = _panel(app_state)
    panel._kilo_ollama_model_names = {"qwen2.5-coder:3b"}
    panel._kilo_ollama_probe_at = time.monotonic() - chat_panel_ollama._OLLAMA_PROBE_TTL_SECONDS - 1.0
    assert panel._needs_ollama_probe("qwen2.5-coder:3b") is True
    panel.deleteLater()


def test_successful_probe_refreshes_cache_timestamp(qapp, app_state) -> None:
    panel = _panel(app_state)
    panel._kilo_ollama_probe_pending = True
    panel._kilo_ollama_probe_payload = ("hello", type("S", (), {"version": "1"})(), "", None)
    panel._kilo_ollama_model_names = set()
    started: list[tuple] = []
    panel._start_kilo_task = lambda *a, **k: started.append((a, k))  # type: ignore[assignment]
    panel._on_ollama_probe_done("granite4.1:3b", {"granite4.1:3b"})
    assert panel._kilo_ollama_model_names == {"granite4.1:3b"}
    assert panel._needs_ollama_probe("granite4.1:3b") is False
    assert started, "the send must resume after a successful probe"
    panel.deleteLater()


def test_unreachable_ollama_reports_and_restores_prompt(qapp, app_state) -> None:
    panel = _panel(app_state)
    panel._kilo_ollama_probe_pending = True
    panel._kilo_ollama_probe_payload = ("fix the bug", type("S", (), {"version": "1"})(), "", None)
    panel._on_ollama_probe_done("granite4.1:3b", ConnectionError("connection refused"))
    assert "fix the bug" in panel.input.toPlainText()
    assert panel._kilo_ollama_probe_pending is False
    panel.deleteLater()


def test_transient_probe_timeout_retries_then_succeeds(qapp, app_state, monkeypatch) -> None:
    panel = _panel(app_state)
    panel._kilo_ollama_probe_pending = True
    panel._kilo_ollama_probe_payload = ("hello", type("S", (), {"version": "1"})(), "", None)
    panel._kilo_ollama_model_names = set()
    started: list[tuple] = []
    panel._start_kilo_task = lambda *a, **k: started.append((a, k))  # type: ignore[assignment]
    monkeypatch.setattr(chat_panel_ollama, "_OLLAMA_PROBE_RETRY_DELAY_SECONDS", 0.0)
    calls = {"n": 0}

    def fake_fetch(_httpx_mod):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("timed out")
        return {"qwen2.5-coder:7b"}

    monkeypatch.setattr(panel, "_fetch_ollama_model_names", fake_fetch)
    panel._probe_ollama_models("qwen2.5-coder:7b")
    assert calls["n"] == 2
    assert started, "the send must resume once a retried probe succeeds"
    panel.deleteLater()
