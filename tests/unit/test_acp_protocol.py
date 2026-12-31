"""Contract tests for the validated ACP protocol layer."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from aura.integrations import acp_protocol as proto

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "acp"


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _session_update(kind: str, **extra: Any) -> dict[str, Any]:
    body = {"sessionId": "ses_1", "update": {"sessionUpdate": kind, **extra}}
    return {"jsonrpc": "2.0", "method": "session/update", "params": body}


def test_envelope_round_trips_all_jsonrpc_shapes() -> None:
    request = proto.parse_rpc_envelope(
        {"jsonrpc": "2.0", "id": 3, "method": "initialize", "params": {"protocolVersion": 1}}
    )
    assert request.kind == "request" and request.method == "initialize"
    request2 = proto.parse_rpc_envelope({"jsonrpc": "2.0", "id": 1, "method": "session/new", "params": {}})
    assert request2.kind == "request"
    note = proto.parse_rpc_envelope({"jsonrpc": "2.0", "method": "initialized", "params": {}})
    assert note.kind == "notification"
    response = proto.parse_rpc_envelope({"jsonrpc": "2.0", "id": 3, "result": {"ok": True}})
    assert response.kind == "response" and response.result == {"ok": True}
    error = proto.parse_rpc_envelope({"jsonrpc": "2.0", "id": 4, "error": {"code": -32602, "message": "bad params"}})
    assert error.kind == "error" and error.error["code"] == -32602


@pytest.mark.parametrize(
    "message",
    [
        {},
        {"jsonrpc": "1.0", "id": 1, "result": {}},
        {"jsonrpc": "2.0", "id": 1, "method": "x", "result": {}},
        {"jsonrpc": "2.0", "id": 1, "method": "x", "params": []},
        {"jsonrpc": "2.0", "id": True, "method": "x", "params": {}},
        {"jsonrpc": "2.0", "id": 1, "result": {}, "error": {"code": 1, "message": "x"}},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": True, "message": "x"}},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": 1}},
        {"jsonrpc": "2.0", "method": ""},
        {"jsonrpc": "2.0"},
    ],
)
def test_corrupt_envelopes_are_rejected_with_structured_errors(message: dict[str, Any]) -> None:
    with pytest.raises(proto.ACPValidationError) as info:
        proto.parse_rpc_envelope(message)
    assert str(info.value)


def test_real_kilo_initialize_fixture_negotiates_verified_capabilities() -> None:
    result = _fixture("kilo_7.8.40_initialize.json")
    caps = proto.validate_initialize_result(result)
    assert caps.protocol_version == 1
    assert caps.agent_name == "Kilo"
    assert caps.agent_version == "7.8.40"
    assert caps.load_session is True
    assert caps.list_sessions is True
    assert caps.close_session is True
    assert caps.fork_session is True
    assert caps.resume_session is True
    assert caps.embedded_context is True
    assert caps.images is True
    assert caps.mcp_http is True and caps.mcp_sse is True
    assert caps.auth_methods and caps.auth_methods[0]["id"] == "kilo-login"
    assert proto.PROTOCOL_COMPATIBILITY.matches(caps)
    assert caps.supports("load_session")
    assert not caps.supports("nonexistent_capability")
    with pytest.raises(proto.ACPValidationError):
        caps.require("nonexistent_capability")


def test_negotiation_rejects_wrong_protocol_and_malformed_fields() -> None:
    result = _fixture("kilo_7.8.40_initialize.json")
    result["protocolVersion"] = 2
    with pytest.raises(proto.ACPValidationError, match="Unsupported ACP protocol"):
        proto.validate_initialize_result(result)
    result = _fixture("kilo_7.8.40_initialize.json")
    result["authMethods"] = [{"id": 4}]
    with pytest.raises(proto.ACPValidationError):
        proto.validate_initialize_result(result)


def test_real_kilo_session_fixture_is_valid() -> None:
    session = _fixture("kilo_7.8.40_session_new.json")
    validated = proto.validate_session_result(session, expected_session_id="ses_fixture_7_8_40")
    assert validated["sessionId"] == "ses_fixture_7_8_40"
    modes, current_mode, models, current_model = __import__(
        "aura.integrations.kilo_acp", fromlist=["KiloACPClient"]
    ).KiloACPClient.extract_session_options(validated)
    assert current_mode == "code"
    assert ("code", "code") in modes
    assert current_model == "ollama/qwen2.5-coder:3b"
    with pytest.raises(proto.ACPValidationError):
        proto.validate_session_result(session, expected_session_id="other")


def test_method_payload_contracts_strict_on_critical_fields() -> None:
    with pytest.raises(proto.ACPValidationError):
        proto.validate_method_params("session/prompt", {"sessionId": "s", "prompt": []})
    with pytest.raises(proto.ACPValidationError):
        proto.validate_method_params("session/prompt", {"sessionId": "s"})
    with pytest.raises(proto.ACPValidationError):
        proto.validate_method_params("session/set_mode", {"sessionId": "s"})
    with pytest.raises(proto.ACPValidationError):
        proto.validate_method_params("session/new", {"cwd": ""})
    assert proto.validate_method_params(
        "session/new", {"cwd": "C:/x", "mcpServers": [], "extensionField": 1}
    )["extensionField"] == 1


def test_capability_gate_reflects_unadvertised_methods() -> None:
    result = _fixture("kilo_7.8.40_initialize.json")
    result["agentCapabilities"].pop("loadSession")
    caps = proto.validate_initialize_result(result)
    assert caps.load_session is False


def test_session_update_validation_and_extension_events() -> None:
    update = _session_update("agent_message_chunk", content={"type": "text", "text": "hi"})
    events = proto.normalize_session_update(update["params"])
    assert events[0].event_type == "agent_message_delta"
    assert events[0].data["content"]["text"] == "hi"
    assert not events[0].extension

    ext = _session_update("future_update_kind", something={"x": 1})
    events = proto.normalize_session_update(ext["params"])
    assert events[0].event_type == "session_update"
    assert events[0].extension is True
    assert events[0].raw_kind == "future_update_kind"

    with pytest.raises(proto.ACPValidationError):
        proto.validate_session_update({"sessionId": "s", "update": {"sessionUpdate": "tool_call"}})
    with pytest.raises(proto.ACPValidationError):
        proto.validate_session_update(
            {"sessionId": "s", "update": {"sessionUpdate": "tool_call_update", "toolCallId": "t", "status": "bogus"}}
        )
    with pytest.raises(proto.ACPValidationError):
        proto.validate_session_update(
            {"sessionId": "s", "update": {"sessionUpdate": "agent_message_chunk", "content": {}}}
        )
    with pytest.raises(proto.ACPValidationError):
        proto.validate_session_update({"update": {"sessionUpdate": "plan", "entries": []}})
