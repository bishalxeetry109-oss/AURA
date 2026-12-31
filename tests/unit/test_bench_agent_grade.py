"""Unit tests for the prefix warm in scripts/bench_agent_grade.py."""
from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "bench_agent_grade.py"
    spec = importlib.util.spec_from_file_location("bench_agent_grade", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _FakeClient:
    initialized = True

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.on_event = object()
        self.on_permission = object()

    def create_session(self, cwd: str) -> dict:
        self.calls.append(("create", cwd))
        return {"sessionId": "s-warm"}

    def set_model(self, session_id: str, model: str) -> None:
        self.calls.append(("model", session_id, model))

    def set_mode(self, session_id: str, mode: str) -> None:
        self.calls.append(("mode", session_id, mode))

    def resolve_permission(self, request_id: str, option_id: object) -> None:
        self.calls.append(("deny", request_id, option_id))

    def close_session(self, session_id: str) -> None:
        self.calls.append(("close", session_id))


def test_warm_prefix_sends_muted_disposable_turn(monkeypatch) -> None:
    module = _load_module()
    client = _FakeClient()
    sent: list[tuple] = []

    def fake_send(c, session_id, prompt, *, policy=None):
        sent.append((session_id, prompt, policy, c.on_event, c.on_permission))
        c.on_permission(type("R", (), {"request_id": "perm-1"})())
        return "ok"

    monkeypatch.setattr(module, "send_prompt_with_policy", fake_send)
    module._warm_prefix(client, Path("/tmp/ws"), "ollama/granite4.1:3b", "code")

    assert sent and sent[0][0] == "s-warm"
    assert sent[0][1] == "Reply with exactly: OK"
    assert sent[0][3] is None
    assert callable(sent[0][4])
    assert ("model", "s-warm", "ollama/granite4.1:3b") in client.calls
    assert ("mode", "s-warm", "code") in client.calls
    assert ("deny", "perm-1", None) in client.calls
    assert ("close", "s-warm") in client.calls
    assert client.on_event is not None and client.on_permission is not None
