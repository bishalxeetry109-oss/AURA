"""Parsing and assembly helpers for OpenAI-compatible streaming tool calls.

This module is diagnostic and validation-only. It never executes a tool and
never promotes assistant text into a tool call; Kilo ACP remains the only
authoritative execution path.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from aura.ai.agent_response import validate_tool_call_arguments, validate_tool_schema

STREAM_DONE = "[DONE]"


class StreamParseError(ValueError):
    """Raised when a response stream cannot be parsed safely."""


@dataclass
class AssembledToolCall:
    index: int
    id: str = ""
    name: str = ""
    arguments_json: str = ""
    arguments: Any = None
    complete: bool = False
    error: str = ""

    def as_call(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": self.arguments_json},
        }


@dataclass
class ToolCallAssembler:
    calls: dict[int, AssembledToolCall] = field(default_factory=dict)
    tool_chunk_count: int = 0

    def add_delta(self, delta_tool_call: Any) -> None:
        if not isinstance(delta_tool_call, dict):
            raise StreamParseError("stream tool_call delta must be an object")
        index = delta_tool_call.get("index", 0)
        if not isinstance(index, int) or isinstance(index, bool):
            raise StreamParseError("stream tool_call index must be an integer")
        call = self.calls.setdefault(index, AssembledToolCall(index=index))
        call_id = delta_tool_call.get("id")
        if call_id:
            call.id += str(call_id)
        function = delta_tool_call.get("function")
        if function is not None:
            if not isinstance(function, dict):
                raise StreamParseError("stream tool_call function must be an object")
            name = function.get("name")
            if name:
                call.name += str(name)
            arguments = function.get("arguments")
            if arguments is not None:
                if not isinstance(arguments, str):
                    raise StreamParseError("stream tool_call arguments must be a JSON string")
                call.arguments_json += arguments
        self.tool_chunk_count += 1

    def finish(self) -> list[AssembledToolCall]:
        for call in self.calls.values():
            if not call.name:
                call.complete = False
                call.error = "tool call has no function name"
                continue
            if not call.arguments_json.strip():
                call.complete = False
                call.error = "tool call arguments are missing"
                continue
            try:
                call.arguments = json.loads(call.arguments_json)
            except json.JSONDecodeError as exc:
                call.complete = False
                call.error = f"tool call arguments are not valid JSON: {exc.msg}"
                continue
            if not isinstance(call.arguments, dict):
                call.complete = False
                call.error = "tool call arguments must be a JSON object"
                continue
            call.complete = True
        return [self.calls[index] for index in sorted(self.calls)]

    def validate(
        self, call: AssembledToolCall, tool_schema: dict[str, Any] | None
    ) -> tuple[bool, str]:
        if not call.complete:
            return False, call.error or "tool call is incomplete"
        if tool_schema is None:
            return False, "declared tool schema is missing"
        schema_ok, schema_error = validate_tool_schema(tool_schema)
        if not schema_ok:
            return False, schema_error
        function = tool_schema.get("function", tool_schema)
        declared_name = function.get("name")
        if declared_name and call.name != declared_name:
            return False, f"tool call name does not match declared tool '{declared_name}'"
        return validate_tool_call_arguments(
            {"name": call.name, "arguments": call.arguments}, tool_schema
        )


@dataclass
class StreamSummary:
    events: int = 0
    reasoning_chunks: int = 0
    content_chunks: int = 0
    tool_chunks: int = 0
    finish_reasons: list[str] = field(default_factory=list)
    saw_done: bool = False
    first_any_seconds: float | None = None
    first_reasoning_seconds: float | None = None
    first_content_seconds: float | None = None
    first_tool_seconds: float | None = None


def parse_sse_data_line(line: str | bytes) -> dict[str, Any] | None:
    """Parse one SSE ``data:`` line; return None for blank/comment lines."""
    text = line.decode("utf-8", errors="replace") if isinstance(line, bytes) else str(line)
    text = text.strip()
    if not text or text.startswith(":"):
        return None
    if not text.startswith("data:"):
        return None
    payload = text[5:].strip()
    if payload == STREAM_DONE:
        return None
    try:
        item = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise StreamParseError(f"invalid SSE JSON payload: {exc.msg}") from exc
    if not isinstance(item, dict):
        raise StreamParseError("SSE data payload must be a JSON object")
    return item


def iter_sse_chunks(lines: Iterable[str | bytes]) -> Iterator[dict[str, Any]]:
    """Yield parsed SSE chunks until ``[DONE]`` or end of stream."""
    for line in lines:
        text = line.decode("utf-8", errors="replace") if isinstance(line, bytes) else str(line)
        if text.strip().startswith("data:") and text.strip()[5:].strip() == STREAM_DONE:
            return
        item = parse_sse_data_line(line)
        if item is not None:
            yield item


def consume_openai_chunk(
    item: dict[str, Any],
    assembler: ToolCallAssembler,
    summary: StreamSummary,
    *,
    elapsed: float = 0.0,
) -> None:
    """Update stream counters and incremental tool-call assembly from one chunk."""
    summary.events += 1
    if summary.first_any_seconds is None:
        summary.first_any_seconds = elapsed
    choices = item.get("choices")
    if not isinstance(choices, list) or not choices:
        return
    choice = choices[0]
    if not isinstance(choice, dict):
        return
    finish_reason = choice.get("finish_reason")
    if isinstance(finish_reason, str) and finish_reason:
        summary.finish_reasons.append(finish_reason)
    delta = choice.get("delta")
    if not isinstance(delta, dict):
        return
    if delta.get("reasoning") or delta.get("reasoning_content"):
        summary.reasoning_chunks += 1
        if summary.first_reasoning_seconds is None:
            summary.first_reasoning_seconds = elapsed
    if delta.get("content"):
        summary.content_chunks += 1
        if summary.first_content_seconds is None:
            summary.first_content_seconds = elapsed
    tool_calls = delta.get("tool_calls")
    if isinstance(tool_calls, list):
        for delta_tool_call in tool_calls:
            assembler.add_delta(delta_tool_call)
            summary.tool_chunks += 1
            if summary.first_tool_seconds is None:
                summary.first_tool_seconds = elapsed
