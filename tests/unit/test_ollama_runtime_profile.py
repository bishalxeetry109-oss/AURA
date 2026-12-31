"""Runtime profile diagnostics for the tuned local Ollama server."""
from __future__ import annotations

import json

from aura.integrations.ollama_runtime import OllamaRuntimeManager


def test_managed_env_is_single_slot_8192():
    from aura.integrations.ollama_runtime import MANAGED_OLLAMA_ENV

    assert MANAGED_OLLAMA_ENV["OLLAMA_NUM_PARALLEL"] == "1"
    assert MANAGED_OLLAMA_ENV["OLLAMA_CONTEXT_LENGTH"] == "8192"
    assert MANAGED_OLLAMA_ENV["OLLAMA_MAX_LOADED_MODELS"] == "1"


def test_runtime_profile_reports_context_and_external_warning(tmp_path, monkeypatch):
    manager = OllamaRuntimeManager(state_path=tmp_path / "state.json")
    monkeypatch.setattr(manager, "api_version", lambda: {"version": "0.40.21"})
    monkeypatch.setattr(
        manager,
        "list_running_models",
        lambda: [
            {
                "name": "granite4.1:3b",
                "context_length": 4096,
                "size": 2_100_000_000,
                "size_vram": 0,
                "expires_at": "2026-12-30T10:00:00Z",
            }
        ],
    )
    profile = manager.runtime_profile("ollama/granite4.1:3b")
    assert profile["model_loaded"] is True
    assert profile["observed_context"] == 4096
    assert profile["expected_context"] == 8192
    assert profile["managed_by_kali"] is False
    assert any("outside KALI" in w for w in profile["warnings"])
    assert any("differs from tuned" in w for w in profile["warnings"])


def test_runtime_profile_clean_when_managed_and_tuned(tmp_path, monkeypatch):
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"pid": 4242, "owned_by_kali": True}), encoding="utf-8")
    manager = OllamaRuntimeManager(state_path=state)
    monkeypatch.setattr("aura.integrations.ollama_runtime._pid_alive", lambda pid: True)
    monkeypatch.setattr(manager, "api_version", lambda: {"version": "0.40.21"})
    monkeypatch.setattr(
        manager,
        "list_running_models",
        lambda: [{"name": "granite4.1:3b", "context_length": 8192}],
    )
    profile = manager.runtime_profile("granite4.1:3b")
    assert profile["managed_by_kali"] is True
    assert profile["observed_context"] == 8192
    assert profile["warnings"] == []


def test_runtime_profile_unreachable(tmp_path, monkeypatch):
    manager = OllamaRuntimeManager(state_path=tmp_path / "state.json")
    monkeypatch.setattr(manager, "api_version", lambda: None)
    profile = manager.runtime_profile()
    assert profile["api_reachable"] is False
    assert profile["warnings"] == ["Ollama API is not reachable."]


def test_restart_forwards_context_length(tmp_path, monkeypatch):
    manager = OllamaRuntimeManager(state_path=tmp_path / "state.json")
    monkeypatch.setattr(manager, "stop", lambda **kwargs: None)
    monkeypatch.setattr("aura.integrations.ollama_runtime.time.sleep", lambda _s: None)
    calls: list[dict] = []
    monkeypatch.setattr(manager, "start", lambda **kwargs: calls.append(kwargs) or "ok")
    assert manager.restart(context_length=8192) == "ok"
    assert calls == [{"context_length": 8192}]
