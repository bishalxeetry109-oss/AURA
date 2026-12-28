"""Validated ACP v1 protocol layer shared by the existing Kilo transport.

This module owns envelopes, method/payload contracts, capability negotiation,
the normalized event registry, and the tool-call state machine. It never opens
a transport or starts a process; ``kilo_acp`` and ``acp_transport`` remain the
single runtime path.
"""
from __future__ import annotations

import json
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

ACP_PROTOCOL_VERSION = 1
VERIFIED_KILO_VERSION = "7.8.40"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class ACPValidationError(ValueError):
    """A protocol violation with a structured, recoverable error shape."""

    def __init__(self, message: str, *, code: int = INVALID_PARAMS, path: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.path = path

    def as_error(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if self.path:
            data["path"] = self.path
        return {"code": self.code, "message": self.message, "data": data or None}


class ACPToolStateError(ACPValidationError):
    """An invalid or out-of-order tool-call transition."""


def _fail(message: str, *, path: str = "", code: int = INVALID_PARAMS) -> None:
    raise ACPValidationError(message, code=code, path=path)


def _object(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(f"{path} must be an object", path=path)
    return value


def _string(value: Any, path: str, *, non_empty: bool = False, max_len: int | None = None) -> str:
    if not isinstance(value, str):
        _fail(f"{path} must be a string", path=path)
    if non_empty and not value.strip():
        _fail(f"{path} must be a non-empty string", path=path)
    if max_len is not None and len(value) > max_len:
        _fail(f"{path} exceeds {max_len} characters", path=path)
    return value


def _optional_string(value: Any, path: str) -> str | None:
    if value is None:
        return None
    return _string(value, path)


def _bool(value: Any, path: str, *, default: bool = False) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        _fail(f"{path} must be a boolean", path=path)
    return value


def _valid_id(value: Any) -> bool:
    return isinstance(value, (int, str)) and not isinstance(value, bool)


@dataclass(frozen=True)
class JsonRpcEnvelope:
    kind: str
    id: int | str | None = None
    method: str = ""
    params: dict[str, Any] | None = None
    result: Any = None
    error: dict[str, Any] | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    def as_message(self) -> dict[str, Any]:
        if self.kind == "request":
            return {
                "jsonrpc": "2.0",
                "id": self.id,
                "method": self.method,
                "params": dict(self.params or {}),
                **self.extras,
            }
        if self.kind == "notification":
            return {
                "jsonrpc": "2.0",
                "method": self.method,
                "params": dict(self.params or {}),
                **self.extras,
            }
        if self.kind == "error":
            return {"jsonrpc": "2.0", "id": self.id, "error": dict(self.error or {}), **self.extras}
        return {"jsonrpc": "2.0", "id": self.id, "result": self.result, **self.extras}


def parse_rpc_envelope(payload: Any) -> JsonRpcEnvelope:
    """Validate a decoded JSON-RPC 2.0 message; raise ACPValidationError on violation."""
    if not isinstance(payload, dict):
        _fail("JSON-RPC message must be an object", code=INVALID_REQUEST)
    if payload.get("jsonrpc") != "2.0":
        _fail("malformed JSON-RPC message: jsonrpc must be '2.0'", code=INVALID_REQUEST)
    has_id = "id" in payload
    has_method = "method" in payload
    has_result = "result" in payload
    has_error = "error" in payload
    id_value = payload.get("id")
    extras = {
        key: value
        for key, value in payload.items()
        if key not in {"jsonrpc", "id", "method", "params", "result", "error"}
    }
    if has_method:
        if has_result or has_error:
            _fail("ACP message mixes request and response fields", code=INVALID_REQUEST)
        method = payload["method"]
        if not isinstance(method, str) or not method.strip():
            _fail("ACP message has an invalid method", code=INVALID_REQUEST)
        params = payload.get("params", {})
        if params is None:
            params = {}
        if not isinstance(params, dict):
            _fail("ACP message params must be an object", path="params")
        if has_id:
            if not _valid_id(id_value):
                _fail("ACP request has an invalid ID", path="id", code=INVALID_REQUEST)
            return JsonRpcEnvelope(
                kind="request",
                id=id_value,
                method=method,
                params=dict(params),
                extras=extras,
            )
        return JsonRpcEnvelope(kind="notification", method=method, params=dict(params), extras=extras)
    if not has_id:
        _fail("ACP message is neither a request nor a response", code=INVALID_REQUEST)
    if not _valid_id(id_value):
        _fail("ACP response has an invalid ID", path="id", code=INVALID_REQUEST)
    if has_result == has_error:
        _fail("ACP response must contain exactly one of result or error", path="result", code=INVALID_REQUEST)
    if has_error:
        error = payload["error"]
        if not isinstance(error, dict):
            _fail("ACP response has a malformed error object", path="error", code=INVALID_REQUEST)
        code = error.get("code")
        message = error.get("message")
        if not isinstance(code, int) or isinstance(code, bool):
            _fail("ACP error code must be an integer", path="error.code", code=INVALID_REQUEST)
        if not isinstance(message, str):
            _fail("ACP error message must be a string", path="error.message", code=INVALID_REQUEST)
        clean_error = {"code": code, "message": message}
        if "data" in error:
            clean_error["data"] = error["data"]
        return JsonRpcEnvelope(kind="error", id=id_value, error=clean_error, extras=extras)
    return JsonRpcEnvelope(kind="response", id=id_value, result=payload["result"], extras=extras)


def make_request(request_id: int | str, method: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
    if not _valid_id(request_id):
        _fail("JSON-RPC request ID must be an integer or string", path="id")
    _string(method, "method", non_empty=True)
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": method,
        "params": dict(params or {}),
    }


def make_notification(method: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
    _string(method, "method", non_empty=True)
    return {"jsonrpc": "2.0", "method": method, "params": dict(params or {})}


def make_response(request_id: int | str, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def make_error(request_id: int | str | None, code: int, message: str, data: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": int(code), "message": str(message)}
    if data is not None:
        error["data"] = data
    payload: dict[str, Any] = {"jsonrpc": "2.0", "error": error}
    if request_id is not None:
        payload["id"] = request_id
    return payload


@dataclass(frozen=True)
class CapabilityDefinition:
    name: str
    description: str
    capability_key: str
    required_methods: tuple[str, ...] = ()


CAPABILITY_DEFINITIONS: tuple[CapabilityDefinition, ...] = (
    CapabilityDefinition("initialize", "ACP v1 initialization", "initialize"),
    CapabilityDefinition("session_new", "Create sessions", "initialize", ("session/new",)),
    CapabilityDefinition(
        "session_prompt", "Stream a prompt turn", "initialize", ("session/prompt",)
    ),
    CapabilityDefinition(
        "permission",
        "Agent asks permission before actions",
        "initialize",
        ("session/request_permission",),
    ),
    CapabilityDefinition("load_session", "Restore a session", "loadSession", ("session/load",)),
    CapabilityDefinition("list_sessions", "List sessions", "sessionCapabilities.list", ("session/list",)),
    CapabilityDefinition("close_session", "Close sessions", "sessionCapabilities.close", ("session/close",)),
    CapabilityDefinition("fork_session", "Fork sessions", "sessionCapabilities.fork", ("session/fork",)),
    CapabilityDefinition("resume_session", "Resume sessions", "sessionCapabilities.resume", ()),
    CapabilityDefinition(
        "set_mode",
        "Select a session mode",
        "sessionCapabilities.setMode",
        ("session/set_mode", "session/set_config_option"),
    ),
    CapabilityDefinition("embedded_context", "Prompt embedded context", "promptCapabilities.embeddedContext", ()),
    CapabilityDefinition("image", "Prompt image content", "promptCapabilities.image", ()),
    CapabilityDefinition("mcp_http", "HTTP MCP servers", "mcpCapabilities.http", ()),
    CapabilityDefinition("mcp_sse", "SSE MCP servers", "mcpCapabilities.sse", ()),
)

CAPABILITY_REGISTRY: dict[str, CapabilityDefinition] = {
    definition.name: definition for definition in CAPABILITY_DEFINITIONS
}


@dataclass(frozen=True)
class AgentCapabilities:
    protocol_version: int
    agent_name: str
    agent_version: str
    load_session: bool = False
    list_sessions: bool = False
    close_session: bool = False
    fork_session: bool = False
    resume_session: bool = False
    set_mode: bool = False
    embedded_context: bool = False
    images: bool = False
    mcp_http: bool = False
    mcp_sse: bool = False
    auth_methods: tuple[dict[str, Any], ...] = ()
    raw_agent: dict[str, Any] = field(default_factory=dict)
    raw_result: dict[str, Any] = field(default_factory=dict)

    def supports(self, feature: str) -> bool:
        flags = {
            "initialize": True,
            "session_new": True,
            "session_prompt": True,
            "permission": True,
            "load_session": self.load_session,
            "list_sessions": self.list_sessions,
            "close_session": self.close_session,
            "fork_session": self.fork_session,
            "resume_session": self.resume_session,
            "set_mode": self.set_mode,
            "embedded_context": self.embedded_context,
            "image": self.images,
            "mcp_http": self.mcp_http,
            "mcp_sse": self.mcp_sse,
        }
        if feature in flags:
            return flags[feature]
        definition = CAPABILITY_REGISTRY.get(feature)
        if definition is None:
            return False
        return bool(_lookup_capability(self.raw_agent, definition.capability_key))

    def require(self, feature: str) -> None:
        if not self.supports(feature):
            _fail(f"Agent did not advertise capability: {feature}", code=METHOD_NOT_FOUND)

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol_version": self.protocol_version,
            "agent_name": self.agent_name,
            "agent_version": self.agent_version,
            "load_session": self.load_session,
            "list_sessions": self.list_sessions,
            "close_session": self.close_session,
            "fork_session": self.fork_session,
            "resume_session": self.resume_session,
            "set_mode": self.set_mode,
            "embedded_context": self.embedded_context,
            "images": self.images,
            "mcp_http": self.mcp_http,
            "mcp_sse": self.mcp_sse,
            "auth_methods": [dict(item) for item in self.auth_methods],
            "raw_agent": json.loads(json.dumps(self.raw_agent, default=str)),
        }


def _lookup_capability(raw: Mapping[str, Any], dotted: str) -> bool:
    current: Any = raw
    for part in dotted.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return False
        current = current[part]
    return current is not False and current is not None


def negotiate_capabilities(initialize_result: dict[str, Any]) -> AgentCapabilities:
    """Validate initialize and produce the authoritative capability view."""
    result = _object(initialize_result, "initialize.result")
    version = result.get("protocolVersion")
    if version != ACP_PROTOCOL_VERSION:
        _fail(
            f"Unsupported ACP protocol version: {version!r} (expected {ACP_PROTOCOL_VERSION})",
            path="protocolVersion",
            code=METHOD_NOT_FOUND,
        )
    agent_capabilities = _object(
        result.get("agentCapabilities", {}), "agentCapabilities"
    )
    agent_info = result.get("agentInfo", {})
    if not isinstance(agent_info, dict):
        _fail("agentInfo must be an object", path="agentInfo")
    auth_methods_raw = result.get("authMethods", [])
    if not isinstance(auth_methods_raw, list):
        _fail("authMethods must be an array", path="authMethods")
    auth_methods: list[dict[str, Any]] = []
    for index, item in enumerate(auth_methods_raw):
        method = _object(item, f"authMethods[{index}]")
        _string(method.get("id"), f"authMethods[{index}].id", non_empty=True)
        if "name" in method:
            _string(method["name"], f"authMethods[{index}].name")
        auth_methods.append(dict(method))
    session_caps = agent_capabilities.get("sessionCapabilities", {})
    if session_caps is not None and not isinstance(session_caps, dict):
        _fail("sessionCapabilities must be an object", path="agentCapabilities.sessionCapabilities")
    session_caps = session_caps or {}
    prompt_caps = agent_capabilities.get("promptCapabilities", {}) or {}
    if not isinstance(prompt_caps, dict):
        _fail("promptCapabilities must be an object", path="agentCapabilities.promptCapabilities")
    mcp_caps = agent_capabilities.get("mcpCapabilities", {}) or {}
    if not isinstance(mcp_caps, dict):
        _fail("mcpCapabilities must be an object", path="agentCapabilities.mcpCapabilities")
    set_mode = (
        _lookup_capability(session_caps, "setMode")
        or _lookup_capability(session_caps, "modes")
    )
    return AgentCapabilities(
        protocol_version=version,
        agent_name=str(agent_info.get("name", "Kilo")),
        agent_version=str(agent_info.get("version", "")),
        load_session=bool(agent_capabilities.get("loadSession", False)),
        list_sessions=_lookup_capability(session_caps, "list"),
        close_session=_lookup_capability(session_caps, "close"),
        fork_session=_lookup_capability(session_caps, "fork"),
        resume_session=_lookup_capability(session_caps, "resume"),
        set_mode=bool(set_mode),
        embedded_context=bool(prompt_caps.get("embeddedContext", False)),
        images=bool(prompt_caps.get("image", False)),
        mcp_http=bool(mcp_caps.get("http", False)),
        mcp_sse=bool(mcp_caps.get("sse", False)),
        auth_methods=tuple(auth_methods),
        raw_agent=dict(agent_capabilities),
        raw_result=dict(result),
    )


@dataclass(frozen=True)
class MethodSpec:
    name: str
    direction: str  # client_request | client_notification | agent_notification | agent_request
    capability: str = ""
    description: str = ""


METHOD_REGISTRY: dict[str, MethodSpec] = {
    "initialize": MethodSpec("initialize", "client_request", "initialize"),
    "initialized": MethodSpec("initialized", "client_notification", "initialize"),
    "authenticate": MethodSpec("authenticate", "client_request", "initialize"),
    "auth/status": MethodSpec("auth/status", "client_request", ""),
    "session/new": MethodSpec("session/new", "client_request", "session_new"),
    "session/load": MethodSpec("session/load", "client_request", "load_session"),
    "session/prompt": MethodSpec("session/prompt", "client_request", "session_prompt"),
    "session/set_mode": MethodSpec("session/set_mode", "client_request", "set_mode"),
    "session/set_config_option": MethodSpec(
        "session/set_config_option", "client_request", "initialize"
    ),
    "session/list": MethodSpec("session/list", "client_request", "list_sessions"),
    "session/close": MethodSpec("session/close", "client_request", "close_session"),
    "session/fork": MethodSpec("session/fork", "client_request", "fork_session"),
    "session/cancel": MethodSpec("session/cancel", "client_notification", "session_prompt"),
    "$/cancelRequest": MethodSpec("$/cancelRequest", "client_notification", "initialize"),
    "session/update": MethodSpec("session/update", "agent_notification", "session_prompt"),
    "session/request_permission": MethodSpec(
        "session/request_permission", "agent_request", "permission"
    ),
}


def method_spec(method: str) -> MethodSpec | None:
    return METHOD_REGISTRY.get(method)


def require_client_method(method: str, capabilities: AgentCapabilities | None = None) -> MethodSpec:
    spec = METHOD_REGISTRY.get(method)
    if spec is None or spec.direction not in {"client_request", "client_notification"}:
        _fail(f"Unsupported ACP method: {method}", code=METHOD_NOT_FOUND)
    if capabilities is not None and spec.capability:
        capabilities.require(spec.capability)
    return spec


def _validate_cwd(params: dict[str, Any], path: str) -> str:
    return _string(params.get("cwd"), f"{path}.cwd", non_empty=True)


def _validate_mcp_servers(params: dict[str, Any], path: str) -> list[Any]:
    servers = params.get("mcpServers", [])
    if not isinstance(servers, list):
        _fail(f"{path}.mcpServers must be an array", path=f"{path}.mcpServers")
    for index, server in enumerate(servers):
        _object(server, f"{path}.mcpServers[{index}]")
    return list(servers)


def validate_method_params(method: str, params: Any, *, direction: str | None = None) -> dict[str, Any]:
    """Validate params for protocol methods, keeping extension fields intact."""
    payload = {} if params is None else _object(params, "params")
    spec = METHOD_REGISTRY.get(method)
    if spec is not None and direction is not None and spec.direction != direction:
        _fail(
            f"Method {method!r} is not valid in direction {direction!r}",
            path="method",
            code=INVALID_REQUEST,
        )
    if method == "initialize":
        version = payload.get("protocolVersion")
        if version != ACP_PROTOCOL_VERSION:
            _fail(
                f"Unsupported ACP protocol version: {version!r}",
                path="protocolVersion",
                code=METHOD_NOT_FOUND,
            )
        client_info = payload.get("clientInfo")
        if client_info is not None:
            info = _object(client_info, "clientInfo")
            _string(info.get("name"), "clientInfo.name", non_empty=True)
            if "version" in info:
                _string(info["version"], "clientInfo.version")
        caps = payload.get("clientCapabilities", {})
        _object(caps, "clientCapabilities")
        return payload
    if method == "initialized":
        return payload
    if method == "authenticate":
        _string(payload.get("methodId"), "methodId", non_empty=True)
        return payload
    if method == "auth/status":
        return payload
    if method == "session/new":
        _validate_cwd(payload, "params")
        _validate_mcp_servers(payload, "params")
        return payload
    if method in {"session/load", "session/fork"}:
        _string(payload.get("sessionId"), "sessionId", non_empty=True)
        _validate_cwd(payload, "params")
        _validate_mcp_servers(payload, "params")
        return payload
    if method == "session/prompt":
        _string(payload.get("sessionId"), "sessionId", non_empty=True)
        prompt = payload.get("prompt")
        if not isinstance(prompt, list) or not prompt:
            _fail("prompt must be a non-empty array", path="prompt")
        for index, item in enumerate(prompt):
            block = _object(item, f"prompt[{index}]")
            _string(block.get("type"), f"prompt[{index}].type", non_empty=True)
            if block.get("type") in {"text", "resource_link"}:
                _string(block.get("text", "" if block.get("type") == "text" else "x"), f"prompt[{index}].text")
        return payload
    if method == "session/set_mode":
        _string(payload.get("sessionId"), "sessionId", non_empty=True)
        _string(payload.get("modeId"), "modeId", non_empty=True)
        return payload
    if method == "session/set_config_option":
        _string(payload.get("sessionId"), "sessionId", non_empty=True)
        _string(payload.get("configId"), "configId", non_empty=True)
        if "value" not in payload:
            _fail("value is required", path="value")
        return payload
    if method == "session/list":
        _validate_cwd(payload, "params")
        if "cursor" in payload and payload["cursor"] is not None:
            _string(payload["cursor"], "cursor")
        return payload
    if method in {"session/close", "session/cancel"}:
        _string(payload.get("sessionId"), "sessionId", non_empty=True)
        return payload
    if method == "$/cancelRequest":
        if not _valid_id(payload.get("id")):
            _fail("id must be an integer or string", path="id")
        return payload
    if method == "session/update":
        return validate_session_update(payload)
    if method == "session/request_permission":
        validate_permission_request(payload)
        return payload
    return payload


def validate_initialize_result(result: Any) -> AgentCapabilities:
    return negotiate_capabilities(_object(result, "initialize.result"))


def validate_session_result(result: Any, *, expected_session_id: str = "") -> dict[str, Any]:
    payload = _object(result, "session.result")
    session_id = _string(payload.get("sessionId"), "sessionId", non_empty=True)
    if expected_session_id and session_id != expected_session_id:
        _fail("Loaded a different session than requested", path="sessionId")
    options = payload.get("configOptions")
    if options is not None:
        if not isinstance(options, list):
            _fail("configOptions must be an array", path="configOptions")
        for index, option in enumerate(options):
            item = _object(option, f"configOptions[{index}]")
            _string(item.get("id"), f"configOptions[{index}].id", non_empty=True)
            if "options" in item and not isinstance(item["options"], list):
                _fail(
                    f"configOptions[{index}].options must be an array",
                    path=f"configOptions[{index}].options",
                )
    return payload


def validate_session_list_result(result: Any) -> dict[str, Any]:
    payload = _object(result, "session/list.result")
    sessions = payload.get("sessions")
    if not isinstance(sessions, list):
        _fail("sessions must be an array", path="sessions")
    for index, session in enumerate(sessions):
        _object(session, f"sessions[{index}]")
    if payload.get("nextCursor") is not None:
        _string(payload["nextCursor"], "nextCursor")
    return payload


def validate_prompt_result(result: Any) -> dict[str, Any]:
    payload = _object(result, "session/prompt.result")
    stop_reason = _string(payload.get("stopReason"), "stopReason", non_empty=True)
    payload["stopReason"] = stop_reason
    return payload


def validate_permission_request(params: Any) -> dict[str, Any]:
    payload = _object(params, "session/request_permission.params")
    _string(payload.get("sessionId"), "sessionId", non_empty=True)
    tool_call = _object(payload.get("toolCall"), "toolCall")
    _string(tool_call.get("toolCallId"), "toolCall.toolCallId", non_empty=True)
    options = payload.get("options")
    if not isinstance(options, list) or not options:
        _fail("options must be a non-empty array", path="options")
    seen: set[str] = set()
    for index, option in enumerate(options):
        item = _object(option, f"options[{index}]")
        option_id = _string(item.get("optionId"), f"options[{index}].optionId", non_empty=True)
        if option_id in seen:
            _fail(f"duplicate permission optionId: {option_id}", path=f"options[{index}].optionId")
        seen.add(option_id)
        if "name" in item:
            _string(item["name"], f"options[{index}].name")
        if "kind" in item:
            _string(item["kind"], f"options[{index}].kind")
    return payload


def validate_permission_response(outcome: Any) -> dict[str, Any]:
    payload = _object(outcome, "permission.response")
    kind = _string(payload.get("outcome"), "outcome", non_empty=True)
    if kind == "selected":
        _string(payload.get("optionId"), "optionId", non_empty=True)
        if "optionId" in payload and not str(payload["optionId"]).strip():
            _fail("optionId must be non-empty", path="optionId")
    elif kind == "cancelled":
        pass
    else:
        _fail(f"Unsupported permission outcome: {kind!r}", path="outcome")
    return payload


SESSION_UPDATE_SCHEMA: dict[str, dict[str, Any]] = {
    "agent_message_chunk": {"fields": {"content": "text_content"}},
    "agent_thought_chunk": {"fields": {"content": "text_content"}},
    "tool_call": {"fields": {"toolCallId": "string", "title": "optional_string"}},
    "tool_call_update": {"fields": {"toolCallId": "string", "status": "optional_string"}},
    "plan": {"fields": {"entries": "array"}},
    "current_mode_update": {"fields": {"currentModeId": "optional_string"}},
    "config_option_update": {"fields": {"configOptions": "array"}},
    "session_info_update": {"fields": {}},
}


def validate_session_update(params: Any) -> dict[str, Any]:
    payload = _object(params, "session/update.params")
    session_id = _string(payload.get("sessionId"), "sessionId", non_empty=True)
    update = _object(payload.get("update"), "update")
    kind = _string(update.get("sessionUpdate"), "update.sessionUpdate", non_empty=True)
    payload["sessionId"] = session_id
    payload["update"] = update
    if kind not in SESSION_UPDATE_SCHEMA:
        return payload
    if kind in {"agent_message_chunk", "agent_thought_chunk"}:
        content = _object(update.get("content"), "update.content")
        if content.get("type") not in {"text", None}:
            _fail("update.content.type must be 'text'", path="update.content.type")
        _string(content.get("text"), "update.content.text")
    elif kind in {"tool_call", "tool_call_update"}:
        _string(update.get("toolCallId"), "update.toolCallId", non_empty=True)
        if "title" in update and update["title"] is not None:
            _string(update["title"], "update.title")
        if "status" in update and update["status"] is not None:
            status = _string(update["status"], "update.status")
            allowed = {"pending", "in_progress", "completed", "failed", "cancelled", "error", "done", "complete"}
            if status.lower() not in allowed:
                _fail(f"Unsupported tool call status: {status!r}", path="update.status")
        if "rawInput" in update and update["rawInput"] is not None:
            _object(update["rawInput"], "update.rawInput")
        raw_output_value = update.get("rawOutput")
        if "rawOutput" in update and raw_output_value is not None and not isinstance(
            raw_output_value, (dict, list, str, int, float, bool)
        ):
            _fail("update.rawOutput has an unsupported shape", path="update.rawOutput")
    elif kind == "plan":
        entries = update.get("entries")
        if not isinstance(entries, list):
            _fail("update.entries must be an array", path="update.entries")
        for index, entry in enumerate(entries):
            _object(entry, f"update.entries[{index}]")
    elif kind == "current_mode_update":
        if update.get("currentModeId") is not None:
            _string(update["currentModeId"], "update.currentModeId")
    elif kind == "config_option_update":
        options = update.get("configOptions")
        if not isinstance(options, list):
            _fail("update.configOptions must be an array", path="update.configOptions")
        for index, option in enumerate(options):
            item = _object(option, f"update.configOptions[{index}]")
            _string(item.get("id"), f"update.configOptions[{index}].id", non_empty=True)
    return payload


@dataclass(frozen=True)
class NormalizedEvent:
    """UI-safe event produced only after envelope and payload validation."""

    event_type: str
    session_id: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    raw_kind: str = ""
    extension: bool = False
    replayed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "session_id": self.session_id,
            "data": dict(self.data),
            "raw_kind": self.raw_kind,
            "extension": self.extension,
            "replayed": self.replayed,
        }


EVENT_REGISTRY: dict[str, str] = {
    "agent_message_start": "Turn stream opened",
    "agent_message_delta": "Assistant text delta",
    "agent_thought_delta": "Assistant reasoning delta",
    "agent_message_complete": "Turn response finished",
    "tool_call_start": "Tool invocation started",
    "tool_call_update": "Tool invocation updated",
    "tool_call_complete": "Tool invocation completed",
    "tool_failure": "Tool invocation failed",
    "plan_update": "Plan entries replaced",
    "permission_request": "Agent requests permission",
    "session_update": "Generic session update",
    "session_status": "Session mode/status changed",
    "runtime_error": "Runtime/protocol error",
    "task_cancelled": "Prompt cancelled",
    "task_completed": "Prompt completed",
}

_SESSION_UPDATE_EVENTS: dict[str, str] = {
    "agent_message_chunk": "agent_message_delta",
    "agent_thought_chunk": "agent_thought_delta",
    "tool_call": "tool_call_start",
    "tool_call_update": "tool_call_update",
    "plan": "plan_update",
    "current_mode_update": "session_status",
    "session_info_update": "session_status",
    "config_option_update": "session_update",
}


def normalize_session_update(
    params: Any, *, replayed: bool = False
) -> list[NormalizedEvent]:
    payload = validate_session_update(params)
    session_id = payload["sessionId"]
    update = payload["update"]
    kind = update["sessionUpdate"]
    event_type = _SESSION_UPDATE_EVENTS.get(kind, "session_update")
    extension = kind not in SESSION_UPDATE_SCHEMA
    data = dict(update)
    if kind in {"tool_call", "tool_call_update"}:
        status = str(update.get("status", "in_progress")).lower()
        if status in {"failed", "error"} or update.get("error"):
            event_type = "tool_failure"
        elif status in {"completed", "complete", "done"}:
            event_type = "tool_call_complete"
        elif kind == "tool_call_update" and status not in {"pending", "in_progress"}:
            event_type = "tool_call_update"
    events = [
        NormalizedEvent(
            event_type=event_type,
            session_id=session_id,
            data=data,
            raw_kind=kind,
            extension=extension,
            replayed=replayed,
        )
    ]
    if kind in {"session_info_update", "current_mode_update"}:
        events.append(
            NormalizedEvent(
                event_type="session_update",
                session_id=session_id,
                data=data,
                raw_kind=kind,
                extension=extension,
                replayed=replayed,
            )
        )
    return events


class ACPEventDispatcher:
    """Validated message boundary for the Kilo ACP client callbacks."""

    def __init__(
        self,
        *,
        on_event: Callable[[NormalizedEvent], None] | None = None,
        dedupe_window: int = 64,
    ) -> None:
        self.on_event = on_event
        self._recent: deque[str] = deque(maxlen=max(0, dedupe_window))
        self._recent_set: set[str] = set()
        self.dropped_duplicates = 0

    def _remember(self, fingerprint: str) -> bool:
        if self._recent.maxlen == 0:
            return False
        if fingerprint in self._recent_set:
            self.dropped_duplicates += 1
            return True
        if len(self._recent) == self._recent.maxlen:
            oldest = self._recent.popleft()
            self._recent_set.discard(oldest)
        self._recent.append(fingerprint)
        self._recent_set.add(fingerprint)
        return False

    def dispatch(self, message: Any) -> list[NormalizedEvent]:
        envelope = parse_rpc_envelope(message)
        if envelope.kind == "notification":
            if envelope.method != "session/update":
                if envelope.method == "session/update":
                    pass
                _fail(
                    f"Unsupported ACP notification: {envelope.method}",
                    path="method",
                    code=METHOD_NOT_FOUND,
                )
            events = normalize_session_update(envelope.params)
            fingerprint = json.dumps(envelope.params, sort_keys=True, default=str)
            non_streaming = all(event.event_type != "agent_message_delta" for event in events)
            if non_streaming and self._remember(fingerprint):
                return []
            if self.on_event is not None:
                for event in events:
                    self.on_event(event)
            return events
        if envelope.kind == "request":
            if envelope.method != "session/request_permission":
                _fail(
                    f"Unsupported ACP agent request: {envelope.method}",
                    path="method",
                    code=METHOD_NOT_FOUND,
                )
            params = validate_permission_request(envelope.params)
            event = NormalizedEvent(
                event_type="permission_request",
                session_id=str(params.get("sessionId", "")),
                data={**params, "request_id": envelope.id},
                raw_kind="session/request_permission",
            )
            if self.on_event is not None:
                self.on_event(event)
            return [event]
        if envelope.kind == "error":
            _fail(
                f"Unexpected error envelope at notification boundary: {envelope.error}",
                code=INVALID_REQUEST,
            )
        _fail("Unexpected response envelope at notification boundary", code=INVALID_REQUEST)
        return []


@dataclass(frozen=True)
class ToolCallRecord:
    tool_call_id: str
    session_id: str
    title: str = ""
    state: str = "pending"
    raw_input: Any = None
    raw_output: Any = None
    error: str = ""
    updates: int = 0

    @property
    def terminal(self) -> bool:
        return self.state in {"completed", "failed", "cancelled"}


_TOOL_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"pending", "in_progress", "completed", "failed", "cancelled"},
    "in_progress": {"in_progress", "completed", "failed", "cancelled"},
    "completed": {"completed"},
    "failed": {"failed"},
    "cancelled": {"cancelled"},
}


def _fail_state(message: str, *, path: str = "status") -> None:
    raise ACPToolStateError(message, path=path)


def _normal_tool_state(status: str) -> str:
    status = status.lower()
    if status in {"complete", "done"}:
        return "completed"
    if status == "error":
        return "failed"
    return status


class ToolCallStateMachine:
    """Tracks tool calls per session with idempotent duplicate handling."""

    def __init__(self) -> None:
        self._calls: dict[tuple[str, str], ToolCallRecord] = {}
        self._order: list[tuple[str, str]] = []
        self.transitions: list[tuple[str, str, str]] = []

    def apply(self, event: NormalizedEvent) -> str:
        kind = event.event_type
        data = event.data
        tool_call_id = str(data.get("toolCallId", ""))
        if not tool_call_id:
            _fail_state("tool call event missing toolCallId", path="toolCallId")
        key = (event.session_id, tool_call_id)
        existing = self._calls.get(key)
        if kind == "tool_call_start":
            state = _normal_tool_state(str(data.get("status", "pending")))
            if state not in _TOOL_TRANSITIONS:
                _fail_state(f"Unsupported tool state: {state}", path="status")
            if existing is not None:
                if existing.state == state and existing.title == str(data.get("title", "")):
                    return "duplicate"
                _fail_state(
                    f"duplicate tool call start for {tool_call_id}",
                    path="toolCallId",
                )
            record = ToolCallRecord(
                tool_call_id=tool_call_id,
                session_id=event.session_id,
                title=str(data.get("title", "")),
                state=state,
                raw_input=data.get("rawInput"),
                updates=1,
            )
            self._calls[key] = record
            self._order.append(key)
            self.transitions.append((tool_call_id, "start", state))
            return "started"
        if kind not in {"tool_call_update", "tool_call_complete", "tool_failure"}:
            return "ignored"
        if existing is None:
            _fail_state(
                f"tool call update without a start event: {tool_call_id}",
                path="toolCallId",
            )
        if kind == "tool_call_complete":
            target = "completed"
        elif kind == "tool_failure":
            target = "failed"
        else:
            target = _normal_tool_state(str(data.get("status", "in_progress")))
        if target not in _TOOL_TRANSITIONS:
            _fail_state(f"Unsupported tool state: {target}", path="status")
        if target not in _TOOL_TRANSITIONS[existing.state]:
            if existing.terminal:
                _fail_state(
                    f"tool call {tool_call_id} already finished as {existing.state}; got {target}",
                    path="status",
                )
            _fail_state(
                f"invalid tool call transition {existing.state} -> {target}",
                path="status",
            )
        if existing.state == target and target in {"pending", "in_progress"}:
            return "duplicate"
        if existing.state == target and existing.terminal:
            return "duplicate"
        raw_output = data.get("rawOutput", existing.raw_output)
        error = existing.error
        if kind == "tool_failure":
            raw_error = data.get("error", "")
            if isinstance(raw_error, dict):
                raw_error = raw_error.get("message", str(raw_error))
            error = str(raw_error or "Tool failed")
        self._calls[key] = ToolCallRecord(
            tool_call_id=tool_call_id,
            session_id=existing.session_id,
            title=str(data.get("title", existing.title)) or existing.title,
            state=target,
            raw_input=data.get("rawInput", existing.raw_input),
            raw_output=raw_output,
            error=error,
            updates=existing.updates + 1,
        )
        self.transitions.append((tool_call_id, existing.state, target))
        return "updated"

    def get(self, session_id: str, tool_call_id: str) -> ToolCallRecord | None:
        return self._calls.get((session_id, tool_call_id))

    def records(self, session_id: str | None = None) -> list[ToolCallRecord]:
        return [
            self._calls[key]
            for key in self._order
            if key in self._calls and (session_id is None or key[0] == session_id)
        ]

    def active(self, session_id: str | None = None) -> list[ToolCallRecord]:
        return [record for record in self.records(session_id) if not record.terminal]

    def reset(self, session_id: str | None = None) -> None:
        if session_id is None:
            self._calls.clear()
            self._order.clear()
            self.transitions.clear()
            return
        for key in [key for key in self._calls if key[0] == session_id]:
            self._calls.pop(key, None)
        self._order = [key for key in self._order if key[0] != session_id]


@dataclass(frozen=True)
class ACPCompatibility:
    protocol_version: int = ACP_PROTOCOL_VERSION
    verified_agent: str = "Kilo ACP"
    verified_version: str = VERIFIED_KILO_VERSION
    observed_capabilities: tuple[str, ...] = (
        "initialize",
        "session_new",
        "session_prompt",
        "permission",
        "load_session",
        "list_sessions",
        "close_session",
        "fork_session",
        "set_mode",
        "embedded_context",
        "image",
        "mcp_http",
        "mcp_sse",
    )
    observed_session_updates: tuple[str, ...] = tuple(SESSION_UPDATE_SCHEMA)
    observed_methods: tuple[str, ...] = tuple(METHOD_REGISTRY)

    def matches(self, capabilities: AgentCapabilities) -> bool:
        return capabilities.protocol_version == self.protocol_version

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol_version": self.protocol_version,
            "verified_agent": self.verified_agent,
            "verified_version": self.verified_version,
            "observed_capabilities": list(self.observed_capabilities),
            "observed_session_updates": list(self.observed_session_updates),
            "observed_methods": list(self.observed_methods),
        }


PROTOCOL_COMPATIBILITY = ACPCompatibility()


def iter_event_types() -> Iterable[str]:
    return EVENT_REGISTRY.keys()
