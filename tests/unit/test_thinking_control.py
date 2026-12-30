"""Thinking-capability probes are cached so config sync never blocks on them."""
from __future__ import annotations

import pytest

from aura.ai import thinking_control


def test_agent_thinking_option_caches_the_capability_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, float]] = []

    class _Manager:
        def __init__(self, base_url):
            self.base_url = base_url

        def show_model(self, name, *, timeout=120.0):
            calls.append((name, timeout))
            return {"capabilities": ["thinking"]}

    monkeypatch.setattr(
        "aura.integrations.ollama_runtime.OllamaRuntimeManager", _Manager
    )

    assert (
        thinking_control.agent_thinking_option(
            "http://thinking-cache-test:1", "cached-model", timeout=2.0
        )
        is False
    )
    assert (
        thinking_control.agent_thinking_option(
            "http://thinking-cache-test:1", "cached-model", timeout=2.0
        )
        is False
    )
    assert calls == [("cached-model", 2.0)]


def test_agent_thinking_option_does_not_cache_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class _Manager:
        def __init__(self, base_url):
            self.base_url = base_url

        def show_model(self, name, *, timeout=120.0):
            calls.append(name)
            return {"error": "timed out"}

    monkeypatch.setattr(
        "aura.integrations.ollama_runtime.OllamaRuntimeManager", _Manager
    )

    base = "http://thinking-cache-test:2"
    assert thinking_control.agent_thinking_option(base, "error-model", timeout=2.0) is None
    assert thinking_control.agent_thinking_option(base, "error-model", timeout=2.0) is None
    assert calls == ["error-model", "error-model"]
    assert thinking_control.cached_thinking_option(base, "error-model") == (False, None)
