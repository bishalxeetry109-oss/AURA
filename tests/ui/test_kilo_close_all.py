"""Bulk-close every open Kilo coding-agent session from the Agent menu."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.storage.db import KiloSessionRecord
from aura.ui.qt import QObject, Signal
from aura.ui.widgets.chat_panel import ChatPanel


def test_close_all_kilo_sessions_closes_each_open_session(qapp, app_state, monkeypatch) -> None:
    from aura.ui.widgets import chat_panel_kilo_session as cp

    panel = ChatPanel(app_state)
    closed: list[str] = []

    class Caps:
        close_session = True
        fork_session = True

    class Client:
        initialized = True
        capabilities = Caps()

        def close_session(self, session_id: str) -> None:
            closed.append(session_id)

        def shutdown(self) -> None:
            return None

    class FakeWorker(QObject):
        completed = Signal(str, object)
        failed = Signal(str, str)
        finished = Signal()

        def __init__(self, action: str, fn, parent=None) -> None:
            super().__init__(parent)
            self._action = action
            self._fn = fn

        def start(self) -> None:
            try:
                result = self._fn()
                self.completed.emit(self._action, result)
            except Exception as exc:  # pragma: no cover - failure path
                self.failed.emit(self._action, str(exc))
            self.finished.emit()

    monkeypatch.setattr(cp, "_KiloControlWorker", FakeWorker)
    panel._kilo_acp_client = Client()
    panel._kilo_control_worker = None
    panel._kilo_session_id = "s1"
    panel._kilo_saved_records = [
        KiloSessionRecord(session_id="s1", project_id="p", project_root="r"),
        KiloSessionRecord(session_id="s2", project_id="p", project_root="r"),
        KiloSessionRecord(session_id="s3", project_id="p", project_root="r", status="closed"),
    ]
    panel._refresh_kilo_session_choices = lambda *_a, **_k: None

    panel.close_all_kilo_sessions()
    for _ in range(30):
        qapp.processEvents()

    assert closed == ["s1", "s2"]
    assert panel._kilo_session_id == ""
    assert getattr(panel, "_kilo_close_queue", []) == []
    panel.close()


def test_close_all_disabled_without_open_sessions(qapp, app_state, monkeypatch) -> None:
    panel = ChatPanel(app_state)
    panel._kilo_saved_records = [
        KiloSessionRecord(session_id="s1", project_id="p", project_root="r", status="closed")
    ]
    panel._kilo_acp_client = None
    panel._sync_kilo_session_actions()
    assert not panel._kilo_close_all_action.isEnabled()
    panel.close()
