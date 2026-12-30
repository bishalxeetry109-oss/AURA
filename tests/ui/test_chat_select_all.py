"""Ctrl+A in the chat feed selects and copies the whole conversation."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt
from aura.ui.widgets.chat_panel import ChatPanel


def test_ctrl_a_selects_and_copies_entire_chat(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    first = panel._add_bubble("You", "First question", kind="user")
    second = panel._add_bubble("KALI", "Second answer", kind="assistant")
    panel.transcript.moveCursor(panel.transcript.textCursor().MoveOperation.Start)

    event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_A,
        Qt.KeyboardModifier.ControlModifier,
    )
    QApplication.sendEvent(second.body, event)

    copied = QApplication.clipboard().text()
    assert "First question" in copied
    assert "Second answer" in copied
    assert first.body.selectedText() == "First question"
    assert second.body.selectedText() == "Second answer"

    QApplication.clipboard().setText("")
    panel._select_all_chat_action.trigger()
    assert "First question" in QApplication.clipboard().text()
    panel.close()


def test_ctrl_a_outside_feed_is_not_intercepted(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel._add_bubble("You", "Do not copy through composer", kind="user")
    QApplication.clipboard().setText("sentinel")

    event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_A,
        Qt.KeyboardModifier.ControlModifier,
    )
    QApplication.sendEvent(panel.input, event)

    assert QApplication.clipboard().text() == "sentinel"
    panel.close()
