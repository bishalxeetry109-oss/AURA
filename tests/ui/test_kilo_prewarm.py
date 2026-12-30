"""Kilo ACP connection prewarm on discovery completion."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_cli import KiloStatus
from aura.ui.qt import QObject, Signal
from aura.ui.widgets import chat_workers
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.chat_panel_kilo_session import ChatPanelKiloSessionMixin


def test_prewarm_starts_connect_worker_once(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[tuple] = []

    class _FakeWorker(QObject):
        connected = Signal(object)
        failed = Signal(str)
        finished = Signal()

        def __init__(self, client, cwd, parent=None):
            super().__init__(parent)
            self.client = client
            self.cwd = cwd
            created.append((client, cwd))

        def start(self) -> None:
            pass

        def isRunning(self) -> bool:  # noqa: N802 (Qt API)
            return False

    monkeypatch.setattr(chat_workers, "_KiloConnectWorker", _FakeWorker)
    panel = ChatPanel(app_state)
    panel._kilo_prewarm_force = True

    assert panel._prewarm_kilo_client() is True
    assert len(created) == 1
    assert created[0][1] == str(app_state.workspace.root)
    assert panel._prewarm_kilo_client() is False

    app_state.config_service.config.kilo.prewarm = False
    panel._kilo_connect_worker = None
    panel._kilo_acp_client = None
    assert panel._prewarm_kilo_client() is False
    panel._kilo_connect_worker = None
    panel._kilo_acp_client = None
    panel.close()


def test_discovery_triggers_prewarm_when_kilo_available(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = ChatPanel(app_state)
    called: list[int] = []
    monkeypatch.setattr(
        panel, "_prewarm_kilo_client", lambda: called.append(1) or True
    )
    status = KiloStatus(available=True, path="kilo", version="test", acp_supported=True)
    panel._on_kilo_discovery_complete(status, [], [], "")
    assert called == [1]
    panel.close()


def test_prewarm_is_disabled_under_pytest_without_force(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    assert panel._prewarm_kilo_client() is False
    assert panel._kilo_connect_worker is None
    panel.close()


def test_prewarm_is_exposed_on_session_mixin() -> None:
    assert hasattr(ChatPanelKiloSessionMixin, "_prewarm_kilo_client")


def test_prewarm_session_is_reused_by_the_first_send(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _FakeWorker(QObject):
        connected = Signal(object)
        failed = Signal(str)
        finished = Signal()

        def __init__(self, client, cwd, parent=None):
            super().__init__(parent)
            self.cwd = cwd
            self.prepare = None

        def start(self) -> None:
            pass

        def isRunning(self) -> bool:  # noqa: N802 (Qt API)
            return False

    monkeypatch.setattr(chat_workers, "_KiloConnectWorker", _FakeWorker)
    panel = ChatPanel(app_state)
    panel._kilo_prewarm_force = True

    assert panel._prewarm_kilo_client() is True
    worker = panel._kilo_connect_worker
    assert callable(worker.prepare)
    worker.prepared = {"sessionId": "sess-warm"}

    panel._on_kilo_connect_ready(panel._kilo_acp_client, worker)

    assert panel._kilo_session_id == "sess-warm"
    assert panel._kilo_session_cwd == str(app_state.workspace.root)
    panel.close()
