"""Elapsed time hint on the agent streaming indicator during cold local starts."""
from __future__ import annotations

import time

from aura.ui.widgets.chat_panel import ChatPanel


def test_streaming_indicator_shows_phase_and_elapsed(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel._kilo_task_phase = "waiting_for_first_response"
    panel._task_started = time.monotonic() - 125
    panel._show_streaming_indicator()

    label = panel._streaming_label
    assert label is not None
    assert label.text() == "Waiting for first response.  2m 05s"

    panel._hide_streaming_indicator()
    panel.close()
