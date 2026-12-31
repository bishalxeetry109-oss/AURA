"""Regression tests for the Ollama runtime TTL caches used on the send path."""
from __future__ import annotations

from aura.integrations.ollama_runtime import OllamaRuntimeManager, clear_runtime_caches


def test_model_max_context_is_cached(monkeypatch) -> None:
    manager = OllamaRuntimeManager()
    calls: list[str] = []

    def fake_show(name: str):
        calls.append(name)
        return {"model_info": {"qwen2.context_length": 32768}}

    monkeypatch.setattr(manager, "show_model", fake_show)
    assert manager.model_max_context("ollama/qwen2.5-coder:7b") == 32768
    assert manager.model_max_context("qwen2.5-coder:7b") == 32768
    assert calls == ["qwen2.5-coder:7b"]


def test_model_max_context_does_not_cache_zero(monkeypatch) -> None:
    manager = OllamaRuntimeManager()
    calls: list[str] = []

    def fake_show(name: str):
        calls.append(name)
        return {}

    monkeypatch.setattr(manager, "show_model", fake_show)
    assert manager.model_max_context("qwen2.5-coder:7b") == 0
    assert manager.model_max_context("qwen2.5-coder:7b") == 0
    assert len(calls) == 2


def test_effective_context_reuses_running_models_snapshot(monkeypatch) -> None:
    manager = OllamaRuntimeManager()
    calls: list[int] = []

    def fake_running():
        calls.append(1)
        return [{"name": "qwen2.5-coder:7b", "context_length": 16384}]

    monkeypatch.setattr(manager, "list_running_models", fake_running)
    first = manager.effective_context("ollama/qwen2.5-coder:7b", configured_context=16384)
    second = manager.effective_context("ollama/qwen2.5-coder:7b", configured_context=16384)
    assert first == second
    assert first["effective_context"] == 16384
    assert len(calls) == 1


def test_clear_runtime_caches_refreshes_context_lookup(monkeypatch) -> None:
    manager = OllamaRuntimeManager()
    calls: list[str] = []

    def fake_show(name: str):
        calls.append(name)
        return {"model_info": {"qwen2.context_length": 32768}}

    monkeypatch.setattr(manager, "show_model", fake_show)
    assert manager.model_max_context("qwen2.5-coder:7b") == 32768
    clear_runtime_caches()
    assert manager.model_max_context("qwen2.5-coder:7b") == 32768
    assert len(calls) == 2


def test_effective_context_no_refresh_never_blocks_send_path(monkeypatch) -> None:
    clear_runtime_caches()
    manager = OllamaRuntimeManager()
    calls: list[int] = []

    def fake_running():
        calls.append(1)
        return []

    monkeypatch.setattr(manager, "list_running_models", fake_running)
    info = manager.effective_context(
        "ollama/qwen2.5-coder:7b",
        configured_context=16384,
        refresh_running=False,
    )
    assert calls == []
    assert info["effective_context"] == 16384
