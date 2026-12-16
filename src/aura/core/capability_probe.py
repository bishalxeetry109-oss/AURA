"""5-point local model capability probe (web parity).

Ports the web IDE's ``/api/ollama/capability-test`` matrix: Chat, Stream,
JSON, Tool Call, and Tool Continuation (loop). The transport is injected as
a ``post_json(path, payload) -> dict`` callable so the probe is unit-testable
without a live Ollama server.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

PostJson = Callable[[str, dict[str, Any]], dict[str, Any]]

_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Get the current weather for a city",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
        },
    },
}


@dataclass
class CapabilityProbeResult:
    """Outcome of the 5-point probe for one model."""

    model: str
    chat_ok: bool | None = None
    streaming_ok: bool | None = None
    structured_output_ok: bool | None = None
    tool_call_ok: bool | None = None
    tool_continuation_ok: bool | None = None
    latency_ms: int = 0
    context_length: int | None = None
    family: str = ""
    quantization: str = ""
    error: str = ""
    details: dict[str, str] = field(default_factory=dict)

    @property
    def passed(self) -> int:
        flags = (
            self.chat_ok,
            self.streaming_ok,
            self.structured_output_ok,
            self.tool_call_ok,
            self.tool_continuation_ok,
        )
        return sum(1 for flag in flags if flag is True)

    @property
    def total(self) -> int:
        return 5

    def summary(self) -> str:
        if self.error:
            return f"{self.model} probe error: {self.error}"
        return (
            f"{self.model} capability probe: {self.passed}/{self.total} checks passed "
            f"({self.latency_ms}ms)"
        )


def _post(post_json: PostJson, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        result = post_json(path, payload)
    except Exception as exc:  # transport-level failure
        return {"error": str(exc)}
    return result if isinstance(result, dict) else {"data": result}


def _metadata(post_json: PostJson, model: str) -> dict[str, Any]:
    show = _post(post_json, "/api/show", {"model": model})
    meta: dict[str, Any] = {}
    details = show.get("details")
    if isinstance(details, dict):
        meta["family"] = str(details.get("family") or "")
        meta["quantization"] = str(details.get("quantization_level") or "")
    model_info = show.get("model_info")
    if isinstance(model_info, dict):
        for key, value in model_info.items():
            if key.endswith(".context_length") and isinstance(value, int):
                meta["context_length"] = value
                break
    return meta


def run_capability_probe(model: str, post_json: PostJson) -> CapabilityProbeResult:
    """Run the 5-point probe against ``model`` using the given transport."""
    result = CapabilityProbeResult(model=model)
    started = time.monotonic()
    meta = _metadata(post_json, model)
    result.family = str(meta.get("family") or "")
    result.quantization = str(meta.get("quantization") or "")
    ctx = meta.get("context_length")
    result.context_length = ctx if isinstance(ctx, int) else None

    # 1. Basic chat
    chat = _post(
        post_json,
        "/api/generate",
        {
            "model": model,
            "prompt": "Reply with OK.",
            "stream": False,
            "options": {"temperature": 0, "num_predict": 16},
        },
    )
    if chat.get("error"):
        result.error = str(chat["error"])
        result.latency_ms = int((time.monotonic() - started) * 1000)
        return result
    chat_text = str(chat.get("response") or "").strip()
    result.chat_ok = bool(chat_text)
    result.details["chat"] = chat_text[:120]

    # 2. Streaming (raw JSON-lines body arrives unparsed as {"raw": ...})
    stream = _post(
        post_json,
        "/api/generate",
        {
            "model": model,
            "prompt": "Count from 1 to 5.",
            "stream": True,
            "options": {"temperature": 0, "num_predict": 24},
        },
    )
    raw = str(stream.get("raw") or "")
    lines = [line for line in raw.splitlines() if line.strip()]
    result.streaming_ok = len(lines) >= 2 and stream.get("error") is None
    if stream.get("error"):
        result.details["stream"] = str(stream["error"])[:120]

    # 3. Structured (JSON) output
    structured = _post(
        post_json,
        "/api/generate",
        {
            "model": model,
            "prompt": 'Return exactly this JSON object: {"ok": true}',
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "num_predict": 64},
        },
    )
    structured_text = str(structured.get("response") or "").strip()
    try:
        parsed = json.loads(structured_text)
        result.structured_output_ok = isinstance(parsed, dict)
    except Exception:
        result.structured_output_ok = False
    result.details["json"] = structured_text[:120]

    # 4. Tool call
    tool_msg = {
        "role": "user",
        "content": "What is the weather in Paris? Use the get_weather tool.",
    }
    tool_res = _post(
        post_json,
        "/api/chat",
        {
            "model": model,
            "messages": [tool_msg],
            "stream": False,
            "tools": [_TOOL_SPEC],
            "options": {"temperature": 0, "num_predict": 128},
        },
    )
    tool_message = {}
    if isinstance(tool_res.get("message"), dict):
        tool_message = tool_res["message"]
    tool_calls = tool_message.get("tool_calls")
    result.tool_call_ok = isinstance(tool_calls, list) and len(tool_calls) > 0
    result.details["tool_call"] = (
        str(tool_calls[0].get("function", {}).get("name", ""))[:80]
        if isinstance(tool_calls, list) and tool_calls
        else str(tool_message.get("content", ""))[:80]
    )

    # 5. Tool continuation (loop): feed a tool result back and expect text.
    if result.tool_call_ok:
        first_call = tool_calls[0]
        follow_up = {
            "role": "user",
            "content": "What is the weather in Paris? Use the get_weather tool.",
        }
        assistant_msg = {
            "role": "assistant",
            "content": "",
            "tool_calls": [first_call],
        }
        tool_result_msg = {
            "role": "tool",
            "content": json.dumps({"temperature_c": 18, "condition": "cloudy"}),
        }
        loop_res = _post(
            post_json,
            "/api/chat",
            {
                "model": model,
                "messages": [follow_up, assistant_msg, tool_result_msg],
                "stream": False,
                "tools": [_TOOL_SPEC],
                "options": {"temperature": 0, "num_predict": 128},
            },
        )
        loop_message = loop_res.get("message")
        continuation = ""
        if isinstance(loop_message, dict):
            continuation = str(loop_message.get("content") or "").strip()
        result.tool_continuation_ok = bool(continuation) and not loop_res.get("error")
        result.details["loop"] = continuation[:120]
    else:
        result.tool_continuation_ok = None

    result.latency_ms = int((time.monotonic() - started) * 1000)
    return result
