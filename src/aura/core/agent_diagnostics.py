"""Secret-free, copyable diagnostics for the coding agent."""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any

_SECRET_PATTERNS = (
    re.compile(r"(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*[^\n]+", re.IGNORECASE),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"\b(?:sk|pk|ghp|gho|github_pat|xoxb|xoxp)-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"),
)


def redact_text(text: str, *, limit: int = 400) -> str:
    """Remove credential-shaped substrings and cap the length."""
    cleaned = str(text or "")
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[redacted]", cleaned)
    cleaned = cleaned.strip()
    return cleaned if len(cleaned) <= limit else cleaned[:limit] + "…"


@dataclass
class AgentDiagnostics:
    acp_connected: bool = False
    acp_initialized: bool = False
    kilo_version: str = ""
    protocol_version: int | None = None
    auth_status: str = ""
    session_id: str = ""
    current_task: str = ""
    selected_model: str = ""
    provider: str = ""
    prompt_tokens_estimated: int = 0
    tool_schema_count: int = 0
    tool_schema_tokens_estimated: int = 0
    structured_tool_call_support: str = "unknown"
    genuine_tool_call_events: int = 0
    assistant_json_warning_count: int = 0
    tool_execution_result: str = ""
    permission_decision: str = ""
    final_task_outcome: str = ""
    task_phase: str = "idle"
    task_duration_seconds: float | None = None
    last_event_type: str = ""
    seconds_since_last_event: float | None = None
    first_response_seconds: float | None = None
    first_meaningful_progress_seconds: float | None = None
    first_reasoning_seconds: float | None = None
    reasoning_event_count: int = 0
    reasoning_duration_seconds: float | None = None
    assistant_message_event_count: int = 0
    first_assistant_seconds: float | None = None
    first_tool_call_seconds: float | None = None
    tool_call_started_count: int = 0
    tool_update_event_count: int = 0
    tool_completed_count: int = 0
    tool_failed_count: int = 0
    tool_lifecycle_event_count: int = 0
    tool_wait_seconds: float = 0.0
    timeout_reason: str = ""
    last_progress_type: str = ""
    seconds_since_last_progress: float | None = None
    prompt_budget: dict[str, Any] = field(default_factory=dict)
    resource_plan: dict[str, Any] = field(default_factory=dict)
    mcp: dict[str, Any] = field(default_factory=dict)
    last_recovery: dict[str, Any] = field(default_factory=dict)
    last_response_preview: str = ""
    pending_permissions: int = 0
    timeout_stage: str = ""
    last_error: str = ""
    cancelling: bool = False
    reconnect_count: int = 0
    recovery_count: int = 0
    timings: dict[str, float] = field(default_factory=dict)
    coordinator: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def report(self) -> str:
        lines = [
            "KALI IDE — Agent diagnostics",
            f"time: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "[ACP]",
            f"connected: {self.acp_connected}",
            f"initialized: {self.acp_initialized}",
            f"kilo_version: {self.kilo_version or 'unknown'}",
            f"protocol_version: {self.protocol_version}",
            f"auth_status: {self.auth_status or 'unknown'}",
            f"session_id: {self.session_id or '(none)'}",
            f"selected_model: {self.selected_model or '(none)'}",
            f"provider: {self.provider or '(unknown)'}",
            f"prompt_tokens_estimated: {self.prompt_tokens_estimated}",
            "",
            "[Tool compatibility]",
            f"tool_schema_count: {self.tool_schema_count}",
            f"tool_schema_tokens_estimated: {self.tool_schema_tokens_estimated}",
            f"structured_tool_call_support: {self.structured_tool_call_support}",
            f"genuine_tool_call_events: {self.genuine_tool_call_events}",
            f"assistant_json_warning_count: {self.assistant_json_warning_count}",
            f"tool_execution_result: {self.tool_execution_result or '(none)'}",
            f"permission_decision: {self.permission_decision or '(none)'}",
            f"final_task_outcome: {self.final_task_outcome or '(none)'}",
            "",
            "[Task]",
            f"phase: {self.task_phase}",
            f"task: {self.current_task or '(none)'}",
            f"duration_seconds: {self.task_duration_seconds}",
            f"last_event_type: {self.last_event_type or '(none)'}",
            f"seconds_since_last_event: {self.seconds_since_last_event}",
            f"first_response_seconds: {self.first_response_seconds}",
            f"first_meaningful_progress_seconds: {self.first_meaningful_progress_seconds}",
            f"first_reasoning_seconds: {self.first_reasoning_seconds}",
            f"reasoning_event_count: {self.reasoning_event_count}",
            f"reasoning_duration_seconds: {self.reasoning_duration_seconds}",
            f"assistant_message_event_count: {self.assistant_message_event_count}",
            f"first_assistant_seconds: {self.first_assistant_seconds}",
            f"first_tool_call_seconds: {self.first_tool_call_seconds}",
            f"tool_call_started_count: {self.tool_call_started_count}",
            f"tool_update_event_count: {self.tool_update_event_count}",
            f"tool_completed_count: {self.tool_completed_count}",
            f"tool_failed_count: {self.tool_failed_count}",
            f"tool_lifecycle_event_count: {self.tool_lifecycle_event_count}",
            f"tool_wait_seconds: {self.tool_wait_seconds}",
            f"last_progress_type: {self.last_progress_type or '(none)'}",
            f"seconds_since_last_progress: {self.seconds_since_last_progress}",
            f"prompt_budget: {self.prompt_budget}",
            f"resource_plan: {self.resource_plan}",
            f"pending_permissions: {self.pending_permissions}",
            f"timeout_stage: {self.timeout_stage or '(none)'}",
            f"timeout_reason: {self.timeout_reason or '(none)'}",
            f"cancelling: {self.cancelling}",
            f"last_error: {self.last_error or '(none)'}",
            f"last_response_preview: {self.last_response_preview or '(none)'}",
            "",
            "[MCP]",
            f"settings_configured: {self.mcp.get('settings_configured', False)}",
            f"server_connected: {self.mcp.get('server_connected', False)}",
            f"custom_tools_exposed: {self.mcp.get('custom_tools_exposed', [])}",
            f"tool_permission_configured: {self.mcp.get('tool_permission_configured', False)}",
            f"live_acp_tool_events_verified: {self.mcp.get('live_acp_tool_events_verified', False)}",
            "",
            "[Recovery]",
            f"reconnect_count: {self.reconnect_count}",
            f"recovery_count: {self.recovery_count}",
            f"last_recovery: {self.last_recovery}",
            f"timings: {self.timings}",
            f"coordinator: {self.coordinator}",
        ]
        if self.notes:
            lines.append("notes: " + "; ".join(self.notes))
        return "\n".join(lines)


def build_agent_diagnostics(
    *,
    client: Any | None = None,
    coordinator: Any | None = None,
    session_id: str = "",
    task_title: str = "",
    selected_model: str = "",
    task_phase: str = "",
    task_started_at: float | None = None,
    last_response_text: str = "",
    pending_permissions: int = 0,
    timeout_stage: str = "",
    last_error: str = "",
    cancelling: bool = False,
    prompt_budget: dict[str, Any] | None = None,
    resource_plan: dict[str, Any] | None = None,
    mcp: dict[str, Any] | None = None,
    tool_schema_count: int = 0,
    tool_schema_tokens_estimated: int = 0,
    structured_tool_call_support: str = "",
    assistant_json_warning_count: int = 0,
    tool_execution_result: str = "",
    permission_decision: str = "",
    final_task_outcome: str = "",
) -> AgentDiagnostics:
    diag = AgentDiagnostics()
    if isinstance(mcp, dict):
        diag.mcp = dict(mcp)
    if client is not None:
        try:
            snapshot = client.diagnostics()
        except Exception as exc:  # pragma: no cover - defensive
            snapshot = {}
            diag.notes.append(f"client diagnostics failed: {type(exc).__name__}")
        if isinstance(snapshot, dict):
            diag.acp_connected = bool(snapshot.get("connected"))
            diag.acp_initialized = bool(snapshot.get("initialized"))
            diag.kilo_version = str(snapshot.get("runtime_version") or "")
            diag.protocol_version = snapshot.get("protocol_version")
            diag.auth_status = str(snapshot.get("auth_status") or "")
            diag.last_event_type = str(snapshot.get("last_event_type") or "")
            diag.seconds_since_last_event = snapshot.get("seconds_since_last_event")
            diag.first_response_seconds = snapshot.get("first_response_seconds")
            diag.first_meaningful_progress_seconds = snapshot.get(
                "first_meaningful_progress_seconds", snapshot.get("first_response_seconds")
            )
            diag.first_reasoning_seconds = snapshot.get("first_reasoning_seconds")
            diag.reasoning_event_count = int(snapshot.get("reasoning_event_count") or 0)
            diag.reasoning_duration_seconds = snapshot.get("reasoning_duration_seconds")
            diag.assistant_message_event_count = int(
                snapshot.get("assistant_message_event_count") or 0
            )
            diag.first_assistant_seconds = snapshot.get("first_assistant_seconds")
            diag.first_tool_call_seconds = snapshot.get("first_tool_call_seconds")
            diag.tool_call_started_count = int(snapshot.get("tool_call_started_count") or 0)
            diag.tool_update_event_count = int(snapshot.get("tool_update_event_count") or 0)
            diag.tool_completed_count = int(snapshot.get("tool_completed_count") or 0)
            diag.tool_failed_count = int(snapshot.get("tool_failed_count") or 0)
            diag.tool_lifecycle_event_count = int(
                snapshot.get("tool_lifecycle_event_count") or 0
            )
            diag.tool_wait_seconds = float(snapshot.get("tool_wait_seconds") or 0.0)
            diag.timeout_reason = str(snapshot.get("timeout_reason") or "")
            diag.last_progress_type = str(snapshot.get("last_progress_type") or "")
            diag.seconds_since_last_progress = snapshot.get("seconds_since_last_progress")
            recovery = snapshot.get("last_recovery")
            if isinstance(recovery, dict):
                diag.last_recovery = recovery
            resource_plan = snapshot.get("resource_plan")
            if isinstance(resource_plan, dict) and resource_plan:
                diag.resource_plan = dict(resource_plan)
            diag.last_error = str(snapshot.get("last_error") or "")
            diag.reconnect_count = int(snapshot.get("reconnect_count") or 0)
            diag.recovery_count = int(snapshot.get("recovery_count") or 0)
            timings = snapshot.get("timings")
            if isinstance(timings, dict):
                diag.timings = {
                    str(k): round(float(v), 3)
                    for k, v in timings.items()
                    if isinstance(v, (int, float))
                }
            session_state = snapshot.get("session_id")
            if session_state and not session_id:
                session_id = str(session_state)
            model = str(snapshot.get("selected_model") or "")
            if model and not selected_model:
                selected_model = model
            if not pending_permissions:
                pending_permissions = int(snapshot.get("pending_permissions") or 0)
            if task_phase in {"", "idle"} and snapshot.get("task_state"):
                task_phase = str(snapshot["task_state"])
            diag.genuine_tool_call_events = int(snapshot.get("tool_call_events") or 0)
            diag.permission_decision = str(snapshot.get("last_permission_decision") or "")
            diag.provider = str(snapshot.get("provider") or "")
    if coordinator is not None:
        try:
            diag.coordinator = coordinator.stats()
        except Exception:
            diag.coordinator = {}
    diag.session_id = session_id
    diag.current_task = redact_text(task_title, limit=140)
    diag.selected_model = selected_model
    diag.task_phase = task_phase or "idle"
    if task_started_at is not None:
        diag.task_duration_seconds = round(max(0.0, time.monotonic() - task_started_at), 2)
    diag.pending_permissions = pending_permissions
    diag.timeout_stage = timeout_stage
    if last_error and not diag.last_error:
        diag.last_error = last_error
    diag.last_error = redact_text(diag.last_error, limit=300)
    diag.cancelling = cancelling
    if isinstance(prompt_budget, dict):
        diag.prompt_budget = dict(prompt_budget)
        diag.prompt_tokens_estimated = int(prompt_budget.get("estimated_prompt_tokens") or 0)
    if isinstance(resource_plan, dict) and resource_plan:
        diag.resource_plan = dict(resource_plan)
    if selected_model:
        diag.provider = diag.provider or (
            "ollama" if selected_model.startswith("ollama/") else selected_model.split("/", 1)[0]
        )
    diag.tool_schema_count = int(tool_schema_count or 0)
    diag.tool_schema_tokens_estimated = int(tool_schema_tokens_estimated or 0)
    if structured_tool_call_support:
        diag.structured_tool_call_support = structured_tool_call_support
    elif diag.genuine_tool_call_events > 0:
        diag.structured_tool_call_support = "verified (ACP tool event)"
    diag.assistant_json_warning_count = int(assistant_json_warning_count or 0)
    diag.tool_execution_result = redact_text(tool_execution_result, limit=200)
    if permission_decision:
        diag.permission_decision = permission_decision
    diag.final_task_outcome = final_task_outcome or diag.task_phase
    diag.last_response_preview = redact_text(last_response_text, limit=160)
    return diag
