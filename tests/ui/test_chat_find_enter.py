"""Chat find bar enter: immediate visibility with a soft 140 ms fade."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aura.ui.motion import motion_allowed


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_show_chat_find_fades_in(qapp, app_state):
    from aura.ui.widgets.chat_panel import ChatPanel

    panel = ChatPanel(app_state)
    try:
        panel._add_bubble("You", "alpha beta", kind="user")
        panel.show_chat_find()
        assert not panel._chat_find_bar.isHidden()
        if motion_allowed():
            import time

            assert panel._chat_find_bar.graphicsEffect() is not None
            deadline = time.monotonic() + 3.0
            while (
                time.monotonic() < deadline
                and panel._chat_find_bar.graphicsEffect() is not None
            ):
                QTest.qWait(20)
                qapp.processEvents()
            assert panel._chat_find_bar.graphicsEffect() is None
        panel.hide_chat_find()
        assert panel._chat_find_bar.isHidden()
    finally:
        panel.close()
        panel.deleteLater()
