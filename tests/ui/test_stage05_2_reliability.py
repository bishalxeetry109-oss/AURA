"""Stage 05.2 reliability regressions: model errors, recovery, leases, shutdown, budget."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.inline_completion import CompletionRequest
from aura.integrations.kilo_acp import ACPCapabilities, ACPPromptResult
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.chat_workers import KiloWorker
from aura.ui.widgets.code_editor import _CompletionWorker


class _FakeACPClient:
    def __init__(self, *, model_error: Exception | None = None, recovered: str = "") -> None:
        self.connected = True
        self.initialized = True
        self.transport = None
        self.capabilities = ACPCapabilities(
            protocol_version=1,
            agent_name="Kilo",
            runtime_version="7.8.40",
            load_session=True,
            list_sessions=False,
            close_session=True,
            fork_session=False,
            set_mode=False,
            auth_status=True,
        )
        self.auth_status = "authenticated"
        self.current_session_id = "s1"
        self.cwd = ""
        self.on_event = None
        self.on_permission = None
        self._model_error = model_error
        self._recovered = recovered
        self.ensure_calls: list[tuple] = []
        self.set_model_calls: list[tuple] = []
        self.selected = ""
        self.closed = False

    def get_capabilities(self):
        return self.capabilities

    def get_auth_status(self):
        return {"status": "authenticated"}

    def ensure_session(self, session_id, cwd, **kwargs):
        self.ensure_calls.append((session_id, cwd, kwargs))
        new_id = self._recovered or session_id
        return {"sessionId": new_id}

    def create_session(self, cwd, **kwargs):
        return {"sessionId": "s1"}

    def set_model(self, session_id, model):
        self.set_model_calls.append((session_id, model))
        if self._model_error is not None:
            raise self._model_error
        self.selected = model
        return {"sessionId": session_id}

    def selected_model(self, session_id):
        return self.selected

    def send_prompt(self, session_id, prompt, **kwargs):
        return ACPPromptResult(
            session_id=session_id,
            stop_reason="end_turn",
            elapsed_seconds=0.1,
            first_event_seconds=0.05,
        )

    def checkpoint(self):
        return ""

    def shutdown(self):
        self.closed = True


def test_worker_fails_when_selected_model_cannot_be_set(qapp) -> None:
    client = _FakeACPClient(model_error=RuntimeError("model not advertised"))
    worker = KiloWorker(
        None,
        client,  # type: ignore[arg-type]
        "hello",
        "ollama/missing:1b",
        "C:/work",
        session_id="s1",
    )
    failures: list[str] = []
    worker.failed.connect(failures.append)
    worker.run()
    assert failures
    assert "Could not select model ollama/missing:1b" in failures[0]
    assert "not advertised" in failures[0]


def test_worker_recovers_session_and_reports_replacement(qapp) -> None:
    client = _FakeACPClient(recovered="s2")
    worker = KiloWorker(
        None,
        client,  # type: ignore[arg-type]
        "hello",
        "kilo/free",
        "C:/work",
        session_id="s_old",
    )
    statuses: list[str] = []
    done: list[tuple] = []
    worker.status.connect(statuses.append)
    worker.finished_ok.connect(lambda code, sid, reason: done.append((code, sid, reason)))
    worker.run()
    assert client.ensure_calls and client.ensure_calls[0][0] == "s_old"
    assert any("Session recovery" in status for status in statuses)
    assert done and done[0][1] == "s2"


def test_completion_worker_releases_helper_lease(qapp) -> None:
    coordinator = AgentCoordinator()
    lease = coordinator.acquire_helper(
        "ghost_text", model="ollama/qwen2.5-coder:1.5b", allow_during_agent=False
    )
    assert lease is not None
    assert coordinator.helper_for_role("ghost_text")

    class _Controller:
        def fetch(self, request):
            return "completion"

    results: list[tuple[int, str]] = []
    worker = _CompletionWorker(
        _Controller(),  # type: ignore[arg-type]
        CompletionRequest(1, "prompt", "model"),
        coordinator=coordinator,
        lease=lease,
    )
    worker.finished_with_result.connect(lambda rid, raw: results.append((rid, raw)))
    worker.run()
    assert results == [(1, "completion")]
    assert not coordinator.helper_for_role("ghost_text")


def test_shutdown_joins_connect_worker_and_closes_client(qapp, app_state) -> None:
    panel = ChatPanel(app_state)

    class _FakeConnectWorker:
        def __init__(self) -> None:
            self.waited: list[int] = []

        def isRunning(self) -> bool:
            return True

        def wait(self, timeout: int | None = None) -> bool:
            self.waited.append(timeout or 0)
            return True

    class _FakeClient:
        def __init__(self) -> None:
            self.closed = False

        def shutdown(self) -> None:
            self.closed = True

    connect_worker = _FakeConnectWorker()
    client = _FakeClient()
    panel._kilo_discovery_worker = None
    panel._kilo_control_worker = None
    panel._kilo_worker = None
    panel._kilo_connect_worker = connect_worker
    panel._kilo_acp_client = client
    panel._shutdown_kilo_client()
    assert connect_worker.waited
    assert client.closed
    assert panel._kilo_connect_worker is None
    assert panel._kilo_shutting_down is True


def test_send_during_connect_handshake_does_not_start_second_task(qapp, app_state) -> None:
    from aura.integrations.kilo_cli import KiloStatus

    class _ConnectWorker:
        def isRunning(self) -> bool:
            return True

        def wait(self, timeout: int | None = None) -> bool:
            return True

    panel = ChatPanel(app_state)
    panel._kilo_connect_worker = _ConnectWorker()
    panel._kilo_acp_client = SimpleNamespace(initialized=False)
    status = KiloStatus(available=True, path="kilo", version="7.8.40", acp_supported=True)
    before = panel.transcript.toPlainText()
    panel._start_kilo_task("fix the bug", status)
    assert panel.transcript.toPlainText() == before
    assert "fix the bug" in panel.input.toPlainText()
    assert panel._kilo_worker is None
    panel._kilo_connect_worker = None
    panel._kilo_acp_client = None
    panel.deleteLater()


def test_prompt_budget_trims_context_but_keeps_user_request(qapp, app_state, monkeypatch) -> None:
    panel = ChatPanel(app_state)
    from aura.integrations.ollama_runtime import OllamaRuntimeManager

    monkeypatch.setattr(
        OllamaRuntimeManager,
        "effective_context",
        lambda self, model, **kwargs: {
            "runtime_context": 1024,
            "source": "runtime-loaded",
            "model_max_context": 32768,
        },
    )
    raw = "Fix the failing parser test"
    prompt = ("[repo-map]\n" + ("context line\n" * 800)) + "\n\n" + raw
    trimmed, info = panel._fit_prompt_to_budget(prompt, raw, "ollama/qwen2.5-coder:3b")
    assert trimmed.endswith(raw)
    assert "context trimmed" in trimmed
    assert info["trimmed"] is True
    assert info["effective_context"] == 1024
    assert info["warnings"]
