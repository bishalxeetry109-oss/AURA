"""Detection and validation for assistant responses from the coding agent.

Local models occasionally emit a raw tool-call object as ordinary text, for
example ``{"name": "Create", "arguments": {...}}``. That text is *never*
executed: Kilo ACP tool-call events are the only authoritative execution path.
This module only classifies what the model wrote so the UI can show a clear
warning instead of pretending the turn produced a real answer.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

ISSUE_EMPTY_RESPONSE = "empty_response"
ISSUE_MALFORMED_TOOL_CALL = "malformed_tool_call"
ISSUE_INVALID_TOOL_ARGUMENTS = "invalid_tool_arguments"
ISSUE_TRUNCATED_TOOL_CALL = "truncated_tool_call"

_TOOL_CALL_KEYS = ("name", "tool", "tool_name", "function")
_ARGUMENT_KEYS = ("arguments", "arguments_json", "input", "parameters", "args")
_LEAD_TOOL_CALL_RE = re.compile(r'^\s*\{\s*"(?:name|tool|tool_name|function)"\s*:')


@dataclass(frozen=True)
class ResponseIssue:
    kind: str
    message: str
    tool_name: str = ""
    raw: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolCallCandidate:
    name: str
    arguments: Any
    valid: bool
    error: str = ""
    raw: str = ""


def _candidate_from_payload(payload: dict[str, Any], raw: str) -> ToolCallCandidate | None:
    if not isinstance(payload, dict):
        return None
    name_key = next((k for k in _TOOL_CALL_KEYS if k in payload), None)
    arg_key = next((k for k in _ARGUMENT_KEYS if k in payload), None)
    if name_key is None and arg_key is None:
        return None
    if name_key is None:
        return ToolCallCandidate(
            name="", arguments=payload.get(arg_key) if arg_key else None,
            valid=False, error="tool call has no name", raw=raw,
        )
    name = payload.get(name_key)
    if isinstance(name, dict):
        name = name.get("name", "")
    if not isinstance(name, str) or not name.strip():
        return ToolCallCandidate(
            name="", arguments=payload.get(arg_key) if arg_key else None,
            valid=False, error="tool call name must be a non-empty string", raw=raw,
        )
    arguments = payload.get(arg_key) if arg_key is not None else None
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return ToolCallCandidate(
                name=name, arguments=arguments, valid=False,
                error="arguments are not valid JSON", raw=raw,
            )
    if arguments is None:
        return ToolCallCandidate(
            name=name, arguments=None, valid=False,
            error="tool call is missing arguments", raw=raw,
        )
    if not isinstance(arguments, dict):
        return ToolCallCandidate(
            name=name, arguments=arguments, valid=False,
            error="tool call arguments must be a JSON object", raw=raw,
        )
    return ToolCallCandidate(name=name, arguments=arguments, valid=True, raw=raw)


def _iter_json_objects(text: str) -> list[tuple[str, dict[str, Any]]]:
    """Find top-level JSON objects embedded in assistant text."""
    decoder = json.JSONDecoder()
    found: list[tuple[str, dict[str, Any]]] = []
    index = 0
    while index < len(text):
        start = text.find("{", index)
        if start < 0:
            break
        try:
            value, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            index = start + 1
            continue
        if isinstance(value, dict):
            found.append((text[start:end], value))
        index = end
    return found


def extract_tool_call_candidates(text: str) -> list[ToolCallCandidate]:
    candidates: list[ToolCallCandidate] = []
    for raw, payload in _iter_json_objects(text or ""):
        candidate = _candidate_from_payload(payload, raw)
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _strip_code_fences(text: str) -> str:
    stripped = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", stripped, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else stripped


def inspect_assistant_response(text: str) -> list[ResponseIssue]:
    """Classify problems in the assistant's final text for one turn."""
    stripped = (text or "").strip()
    if not stripped:
        return [
            ResponseIssue(
                kind=ISSUE_EMPTY_RESPONSE,
                message=(
                    "Kilo completed the turn without producing any assistant text. "
                    "The model may have stopped early or the response was dropped."
                ),
            )
        ]
    issues: list[ResponseIssue] = []
    unfenced = _strip_code_fences(stripped)
    candidates = extract_tool_call_candidates(stripped)
    whole_is_candidate = any(candidate.raw.strip() == unfenced for candidate in candidates) or bool(
        _LEAD_TOOL_CALL_RE.match(unfenced) and len(candidates) == 1
    )
    if not whole_is_candidate and not _LEAD_TOOL_CALL_RE.match(unfenced):
        # Normal prose that happens to embed JSON (examples, diffs) is fine.
        return []
    for candidate in candidates:
        if not candidate.valid:
            issues.append(
                ResponseIssue(
                    kind=ISSUE_INVALID_TOOL_ARGUMENTS
                    if candidate.name
                    else ISSUE_MALFORMED_TOOL_CALL,
                    message=(
                        f"The model tried to call tool '{candidate.name or '?'}' as plain text "
                        f"but the call was invalid ({candidate.error}). It was not executed."
                    ),
                    tool_name=candidate.name,
                    raw=candidate.raw[:500],
                )
            )
        elif whole_is_candidate:
            issues.append(
                ResponseIssue(
                    kind=ISSUE_MALFORMED_TOOL_CALL,
                    message=(
                        f"The model emitted a raw tool call ({candidate.name}) as plain text "
                        "instead of a real tool invocation. It was not executed."
                    ),
                    tool_name=candidate.name,
                    raw=candidate.raw[:500],
                )
            )
    if not candidates and _LEAD_TOOL_CALL_RE.match(unfenced):
        issues.append(
            ResponseIssue(
                kind=ISSUE_TRUNCATED_TOOL_CALL,
                message=(
                    "The model started a tool call but produced incomplete JSON. "
                    "It was not executed."
                ),
                raw=unfenced[:500],
            )
        )
    return issues


def validate_tool_schema(schema: Any) -> tuple[bool, str]:
    """Validate the shape of a JSON-schema tool definition before display."""
    if not isinstance(schema, dict):
        return False, "tool schema is not an object"
    function = schema.get("function", schema)
    if not isinstance(function, dict):
        return False, "tool schema function must be an object"
    name = function.get("name")
    if not isinstance(name, str) or not name.strip():
        return False, "tool schema name is missing"
    parameters = function.get("parameters")
    if not isinstance(parameters, dict):
        return False, "tool schema parameters must be an object"
    if parameters.get("type") not in (None, "object"):
        return False, "tool schema parameters type must be object"
    required = parameters.get("required", [])
    if not isinstance(required, list) or not all(isinstance(item, str) for item in required):
        return False, "tool schema required must be a list of strings"
    properties = parameters.get("properties", {})
    if not isinstance(properties, dict):
        return False, "tool schema properties must be an object"
    for key in required:
        if key not in properties:
            return False, f"required argument '{key}' is not defined in properties"
    return True, ""


def validate_tool_call_arguments(call: Any, schema: Any) -> tuple[bool, str]:
    """Check a structured tool call against its declared required arguments."""
    function = schema.get("function", schema) if isinstance(schema, dict) else {}
    name = function.get("name") if isinstance(function, dict) else ""
    if not isinstance(call, dict):
        return False, "tool call is not an object"
    if name and call.get("name") not in (None, "", name):
        return False, f"tool call name does not match declared tool '{name}'"
    arguments = call.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return False, "tool call arguments are not valid JSON"
    if not isinstance(arguments, dict):
        return False, "tool call arguments must be a JSON object"
    required = function.get("parameters", {}).get("required", []) if isinstance(function, dict) else []
    missing = [key for key in required if key not in arguments]
    if missing:
        return False, "missing required argument(s): " + ", ".join(missing)
    return True, ""


def validate_tool_call_payload(payload: Any) -> tuple[bool, str]:
    """Validate an ACP tool-call payload before anything acts on it."""
    if not isinstance(payload, dict):
        return False, "tool call payload is not an object"
    name = payload.get("name", payload.get("title", ""))
    if not isinstance(name, str) or not name.strip():
        return False, "tool call name is missing"
    arguments = payload.get("arguments", payload.get("raw_input"))
    if arguments is not None and not isinstance(arguments, (dict, str)):
        return False, "tool call arguments must be an object or JSON string"
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError:
            return False, "tool call arguments are not valid JSON"
        if not isinstance(parsed, dict):
            return False, "tool call arguments must be a JSON object"
    return True, ""


def response_ok(text: str) -> bool:
    """True when the assistant text can be shown as a real answer."""
    return not any(issue.kind != ISSUE_TRUNCATED_TOOL_CALL for issue in inspect_assistant_response(text))
