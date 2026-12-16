"""D5 message feed overhaul: right-aligned user turns, header badges,
per-turn execution traces and the streaming indicator."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from PySide6.QtWidgets import QSpacerItem

from aura.core.state import AppState
from aura.integrations.kilo_acp import AgentMessageDelta
from aura.ui.main_window import MainWindow
from aura.ui.widgets.chat_panel import _ExecutionTrace


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    win.show()
    return win


def test_user_turn_is_right_aligned_with_bubble_timestamp(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    bubble = win.chat_panel._add_bubble("You", "hello", kind="user")
    lay = bubble.layout()
    assert any(isinstance(lay.itemAt(i), QSpacerItem) for i in range(lay.count()))
    assert bubble.time_label.parent() is bubble.bubble
    assert bubble.bubble.maximumWidth() == 560
    win.close()


def test_assistant_header_badge(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    bubble = win.chat_panel._add_bubble("KALI", "", kind="assistant")
    bubble.set_header("agent", "Hybrid → Ollama", "m1", True, "01:47 AM")
    text = bubble.header_badge.text()
    assert text.startswith("ASSISTANT · ")
    assert "Hybrid → Ollama" in text and "m1" in text
    assert text.endswith("Local · 01:47 AM")
    win.close()


def test_tool_rows_group_into_collapsed_execution_trace(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    panel = win.chat_panel
    assistant = panel._add_bubble("KALI", "", kind="assistant")
    panel._active_assistant = assistant
    trace = panel._ensure_trace()
    assert isinstance(trace, _ExecutionTrace)
    assert panel.chat_layout.indexOf(trace) > panel.chat_layout.indexOf(assistant)
    panel._add_tool_row("run_command", "pytest -q", ok=True)
    panel._add_tool_row("read_file", "src/x.py", ok=True)
    assert trace.event_count == 2
    assert trace.body_host.isHidden()
    trace.header.setChecked(True)
    assert not trace.body_host.isHidden()
    win.close()


def test_streaming_indicator_lifecycle(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    panel = win.chat_panel
    assistant = panel._add_bubble("KALI", "", kind="assistant")
    panel._active_assistant = assistant
    panel._show_streaming_indicator()
    assert panel._streaming_label is not None
    assert panel._streaming_label.text() == "Generating response…"
    panel._on_kilo_event(AgentMessageDelta(session_id="s1", text="text arrived"))
    assert panel._streaming_label is None
    win.close()
