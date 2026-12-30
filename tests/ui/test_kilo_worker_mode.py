"""Kilo session mode: the chosen mode reaches Kilo before the prompt is sent."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets import chat_workers
from aura.ui.widgets.chat_panel import ChatPanel, KiloWorker


class _FakeClient:
    def __init__(self, *, current_mode: str = "code") -> None:
        self.connected = True
        self.initialized = True
        self.on_event = None
        self.on_permission = None
        self.auth_status = "unknown"
        self.current_mode = current_mode
        self.mode_calls: list[str] = []
        self.order: list[str] = []

    def get_capabilities(self) -> SimpleNamespace:
        return SimpleNamespace(
            auth_status=None,
            runtime_version="test",
            protocol_version=1,
            auth_methods=(),
        )

    def create_session(self, cwd: str, mcp_servers=None) -> dict:  # noqa: ANN001 - fake ACP client
        self.order.append("create_session")
        return self._payload()

    def set_model(self, session_id: str, model: str) -> dict:
        self.order.append("set_model")
        return self._payload()

    def set_mode(self, session_id: str, mode_id: str) -> dict:
        self.order.append("set_mode")
        self.mode_calls.append(mode_id)
        self.current_mode = mode_id
        return self._payload()

    def selected_model(self, session_id: str) -> str:
        return ""

    def _payload(self) -> dict:
        return {
            "sessionId": "s1",
            "configOptions": [
                {
                    "id": "mode",
                    "currentValue": self.current_mode,
                    "options": [
                        {"value": "code", "name": "code"},
                        {"value": "plan", "name": "plan"},
                    ],
                },
                {"id": "model", "currentValue": "", "options": []},
            ],
        }


def _run_worker(monkeypatch, client: _FakeClient, *, mode: str) -> KiloWorker:
    def fake_prompt(c, session_id, prompt, *, policy=None, timeout=None):  # noqa: ANN001
        client.order.append("prompt")
        return SimpleNamespace(stop_reason="end_turn", exit_code=0, session_id=session_id)

    monkeypatch.setattr(chat_workers, "send_prompt_with_policy", fake_prompt)
    worker = KiloWorker(
        None,  # type: ignore[arg-type] - CLI unused on the ACP path
        client,  # type: ignore[arg-type]
        "do the thing",
        "kilo/test-model",
        "C:/tmp/workspace",
        mode=mode,
    )
    worker.run()
    return worker


def test_worker_applies_mode_before_prompt(qapp, monkeypatch) -> None:
    client = _FakeClient(current_mode="code")
    _run_worker(monkeypatch, client, mode="plan")
    assert client.mode_calls == ["plan"]
    assert client.order == ["create_session", "set_model", "set_mode", "prompt"]


def test_worker_skips_mode_when_kilo_already_uses_it(qapp, monkeypatch) -> None:
    client = _FakeClient(current_mode="code")
    _run_worker(monkeypatch, client, mode="code")
    assert client.mode_calls == []
    assert client.order == ["create_session", "set_model", "prompt"]


def _panel(app_state) -> ChatPanel:
    panel = ChatPanel(app_state)
    panel._start_kilo_discovery = lambda: None
    return panel


def test_mode_id_uses_slash_label_before_first_session(qapp, app_state) -> None:
    panel = _panel(app_state)
    panel._set_mode_label("Plan")
    assert panel._kilo_mode_id() == "plan"
    panel._set_mode_label("Debug")
    assert panel._kilo_mode_id() == "debug"
    panel.deleteLater()


def test_mode_id_prefers_combo_selection(qapp, app_state) -> None:
    panel = _panel(app_state)
    panel.kilo_mode_combo.addItem("code", "code")
    panel.kilo_mode_combo.addItem("orchestrator", "orchestrator")
    panel._set_mode_label("Code")
    panel.kilo_mode_combo.setCurrentIndex(1)
    assert panel._kilo_mode_id() == "orchestrator"
    panel.deleteLater()
