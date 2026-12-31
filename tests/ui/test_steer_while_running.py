"""Mid-turn steering: /steer cancels the running turn and applies the correction."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.chat_panel import ChatPanel


class _FakeWorker:
    def __init__(self) -> None:
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def isRunning(self) -> bool:  # noqa: N802 (Qt API)
        return True


def test_steer_when_idle_just_puts_text_in_composer(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    handled = panel._handle_slash_command("/steer focus on the parser")
    assert handled is False
    assert panel.input.toPlainText() == "focus on the parser"
    panel.close()


def test_steer_cancels_running_turn_and_routes_after_cleanup(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = ChatPanel(app_state)
    worker = _FakeWorker()
    panel._kilo_worker = worker
    routed: list[tuple] = []
    monkeypatch.setattr(panel, "_route_prompt", lambda *args, **kwargs: routed.append(args))

    assert panel._handle_slash_command("/steer use the existing helper") is True
    assert worker.cancelled is True
    assert panel._cancel_requested is True
    assert panel._kilo_steer_prompt == "use the existing helper"
    assert routed == []

    panel._cleanup_kilo_worker()
    assert panel._kilo_steer_prompt == ""
    assert panel._cancel_requested is False
    assert len(routed) == 1
    assert routed[0][0] == "use the existing helper"
    panel.close()
