"""Tests for the 5-point model capability probe."""
from __future__ import annotations

import json

from aura.core.capability_probe import CapabilityProbeResult, run_capability_probe


def _tool_call_response() -> dict:
    return {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "function": {
                        "name": "get_weather",
                        "arguments": {"city": "Paris"},
                    }
                }
            ],
        }
    }


def _full_post_json(path: str, payload: dict):
    """Fake Ollama transport that passes all five checks."""
    if path == "/api/show":
        return {
            "details": {"family": "qwen3", "quantization_level": "Q4_K_M"},
            "model_info": {"qwen3.context_length": 32768},
        }
    if path == "/api/generate":
        if payload.get("format") == "json":
            return {"response": '{"ok": true}'}
        if payload.get("stream"):
            return {"raw": '{"a":1}\n{"a":2}\n'}
        return {"response": "OK"}
    if path == "/api/chat":
        if any(m.get("role") == "tool" for m in payload.get("messages", [])):
            return {"message": {"role": "assistant", "content": "It is 18°C and cloudy."}}
        return _tool_call_response()
    raise AssertionError(f"unexpected path {path}")


class TestCapabilityProbe:
    def test_all_five_checks_pass(self) -> None:
        result = run_capability_probe("qwen3:3b", _full_post_json)
        assert result.passed == 5
        assert result.chat_ok and result.streaming_ok and result.structured_output_ok
        assert result.tool_call_ok and result.tool_continuation_ok
        assert result.family == "qwen3"
        assert result.quantization == "Q4_K_M"
        assert result.context_length == 32768
        assert result.latency_ms >= 0
        assert "5/5" in result.summary()

    def test_transport_error_short_circuits(self) -> None:
        def failing(path: str, payload: dict) -> dict:
            return {"error": "connection refused"}

        result = run_capability_probe("m", failing)
        assert result.error == "connection refused"
        assert result.passed == 0
        assert "probe error" in result.summary()

    def test_tool_continuation_skipped_without_tool_call(self) -> None:
        def no_tools(path: str, payload: dict) -> dict:
            if path == "/api/show":
                return {}
            if path == "/api/generate":
                if payload.get("stream"):
                    return {"raw": '{"a":1}\n{"a":2}\n'}
                if payload.get("format") == "json":
                    return {"response": '{"ok": true}'}
                return {"response": "OK"}
            return {"message": {"role": "assistant", "content": "It is sunny."}}

        result = run_capability_probe("m", no_tools)
        assert result.tool_call_ok is False
        assert result.tool_continuation_ok is None
        assert result.passed == 3

    def test_result_defaults(self) -> None:
        empty = CapabilityProbeResult(model="m")
        assert empty.passed == 0
        assert empty.total == 5


class TestOllamaRuntimeProbe:
    def test_manager_method_uses_its_transport(self) -> None:
        """OllamaRuntimeManager.capability_probe delegates with its post_json."""
        from aura.integrations.ollama_runtime import OllamaRuntimeManager

        manager = OllamaRuntimeManager()
        calls: list[str] = []

        def fake_post(path: str, payload: dict) -> dict:
            calls.append(path)
            return {"error": f"stub: {path}"}

        manager._post_json = fake_post  # type: ignore[method-assign]
        result = manager.capability_probe("m")
        assert calls[0] == "/api/show"
        assert "/api/generate" in calls
        assert result.error.startswith("stub")
        assert json.loads('{"format": "json"}') is not None  # sanity: module import
