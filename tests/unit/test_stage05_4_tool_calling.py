"""Stage 05.4 structured tool-calling compatibility regressions."""
from __future__ import annotations

from aura.integrations.kilo_acp import KiloACPClient, ToolCallComplete, ToolCallStart


def test_genuine_tool_call_event_mapping_and_diagnostic_counters() -> None:
    client = KiloACPClient()
    start = client._map_update(
        "s1",
        {
            "sessionUpdate": "tool_call",
            "toolCallId": "call-1",
            "title": "Read README.md",
            "status": "pending",
        },
        False,
    )
    update = client._map_update(
        "s1",
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "call-1",
            "title": "Read README.md",
            "status": "completed",
            "rawOutput": "contents",
        },
        False,
    )
    assert isinstance(start[0], ToolCallStart)
    assert isinstance(update[0], ToolCallComplete)
    client._emit(start[0])
    client._emit(update[0])
    snapshot = client.diagnostics()
    assert snapshot["tool_call_events"] == 1
