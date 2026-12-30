"""Stage 05.4 structured tool-calling compatibility regressions."""
from __future__ import annotations

from aura.ai.agent_response import (
    ISSUE_MALFORMED_TOOL_CALL,
    inspect_assistant_response,
    validate_tool_call_arguments,
    validate_tool_schema,
)
from aura.integrations.kilo_acp import KiloACPClient, ToolCallComplete, ToolCallStart

SCHEMA = {
    "type": "function",
    "function": {
        "name": "read_known_file",
        "description": "Read a known file. Read-only.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
}


def test_tool_schema_validation_accepts_valid_and_rejects_invalid() -> None:
    assert validate_tool_schema(SCHEMA) == (True, "")
    assert validate_tool_schema({"type": "function", "function": {"name": "x"}})[0] is False
    bad = {
        "type": "function",
        "function": {
            "name": "x",
            "parameters": {"type": "object", "properties": {}, "required": ["path"]},
        },
    }
    ok, reason = validate_tool_schema(bad)
    assert ok is False
    assert "required argument 'path'" in reason


def test_tool_call_arguments_require_schema_fields() -> None:
    assert validate_tool_call_arguments({"name": "read_known_file", "arguments": {"path": "README.md"}}, SCHEMA) == (
        True,
        "",
    )
    ok, reason = validate_tool_call_arguments({"name": "read_known_file", "arguments": {}}, SCHEMA)
    assert ok is False
    assert "path" in reason
    ok, reason = validate_tool_call_arguments({"name": "other", "arguments": {"path": "x"}}, SCHEMA)
    assert ok is False
    assert "does not match" in reason


def test_malformed_assistant_json_is_reported_and_never_executable() -> None:
    issues = inspect_assistant_response(
        '```json\n{"name": "read_known_file", "arguments": {"path": "README.md"}}\n```'
    )
    assert [issue.kind for issue in issues] == [ISSUE_MALFORMED_TOOL_CALL]
    assert issues[0].details == {}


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


