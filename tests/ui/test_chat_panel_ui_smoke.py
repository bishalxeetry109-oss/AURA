"""Direct smoke test for the chat panel UI mixin construction."""
from __future__ import annotations

try:
    import PySide6  # noqa: F401
except Exception:
    import pytest

    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.chat_panel import ChatPanel


def test_chat_panel_ui_builds_expected_controls(qapp, app_state):
    panel = ChatPanel(app_state)
    for name in (
        "input",
        "send_btn",
        "cancel_btn",
        "chat_body",
        "kilo_model",
        "kilo_mode_combo",
        "approval_card",
        "_context_bar",
        "budget_chip",
    ):
        assert getattr(panel, name, None) is not None, name
    assert panel.send_btn.isEnabled() is True
    panel.attach_context("Notes", "some context")
    assert panel._context_bar.isHidden() is False
    panel.remove_context("Notes")
    assert panel._context_bar.isHidden() is True
    panel.deleteLater()
