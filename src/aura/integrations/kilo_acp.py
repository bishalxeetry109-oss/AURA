"""Capability-aware ACP v1 client for the installed Kilo CLI."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeAlias

from aura.integrations.acp_protocol import (
    ACPValidationError,
    parse_rpc_envelope,
    validate_initialize_result,
    validate_method_params,
    validate_permission_request,
    validate_prompt_result,
    validate_session_result,
    validate_session_update,
)
from aura.integrations.acp_transport import (
    ACPRemoteError,
    ACPRequest,
    ACPRequestCancelled,
    ACPRequestTimeout,
    ACPTransport,
    ACPTransportClosed,
    ACPTransportError,
)
from aura.integrations.kilo_process import launch_acp_process


class KiloACPError(RuntimeError):
    """Base error for Kilo ACP protocol and lifecycle failures."""


class ACPUnsupportedOperation(KiloACPError):
    """Raised when Kilo did not advertise a requested ACP operation."""


class KiloACPAuthenticationRequired(KiloACPError):
    """Raised when Kilo reports that local authentication is required."""


class KiloACPBusy(KiloACPError):
    """Raised when a prompt is submitted while another one is already running."""


class KiloACPPromptTimeout(KiloACPError, ACPRequestTimeout):
    """Raised when a prompt exceeds its bounded lifecycle budget."""

    def __init__(
        self,
        message: str,
        *,
        stage: str = "",
        elapsed: float = 0.0,
        last_event_age: float | None = None,
        last_event_type: str = "",
        session_id: str = "",
        policy: str = "",
    ) -> None:
        super().__init__(message)
        self.stage = stage
        self.elapsed = elapsed
        self.last_event_age = last_event_age
        self.last_event_type = last_event_type
        self.session_id = session_id
        self.policy = policy

    def diagnostics(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "elapsed_seconds": round(self.elapsed, 2),
            "last_event_age_seconds": None
            if self.last_event_age is None
            else round(self.last_event_age, 2),
            "last_event_type": self.last_event_type,
            "session_id": self.session_id,
            "policy": self.policy,
        }


@dataclass(frozen=True)
class PromptTimeoutPolicy:
    """Separate budgets for first response, stall detection and total prompt."""

    name: str = "agent"
    first_event_timeout: float = 180.0
    stall_timeout: float = 300.0
    prompt_timeout: float = 1800.0

    @classmethod
    def inline(cls) -> PromptTimeoutPolicy:
        return cls(name="inline", first_event_timeout=45.0, stall_timeout=90.0, prompt_timeout=300.0)

    @classmethod
    def agent(cls) -> PromptTimeoutPolicy:
        return cls(name="agent", first_event_timeout=360.0, stall_timeout=300.0, prompt_timeout=1800.0)

    @classmethod
    def local_agent(cls) -> PromptTimeoutPolicy:
        """Relaxed first-event budget for local models on CPU.

        Prefilling a few thousand prompt tokens on CPU can take several minutes
        before the first streamed event, and the same wait repeats after each
        tool result, so both the first-event and stall budgets are relaxed.
        """
        return cls(
            name="local-agent",
            first_event_timeout=900.0,
            stall_timeout=900.0,
            prompt_timeout=3600.0,
        )

    @classmethod
    def automation(cls, timeout: float = 1800.0) -> PromptTimeoutPolicy:
        total = max(60.0, float(timeout))
        return cls(
            name="automation",
            first_event_timeout=min(180.0, total / 2),
            stall_timeout=min(300.0, total / 2),
            prompt_timeout=total,
        )


@dataclass(frozen=True)
class ACPOption:
    option_id: str
    name: str
    kind: str = ""

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> ACPOption:
        return cls(
            option_id=str(payload.get("optionId", "")),
            name=str(payload.get("name", payload.get("label", ""))),
            kind=str(payload.get("kind", "")),
        )


@dataclass(frozen=True)
class ACPAuthMethod:
    method_id: str
    name: str
    kind: str = ""
    description: str = ""


@dataclass(frozen=True)
class ACPErrorInfo:
    code: int | None
    message: str
    data: Any = None


@dataclass(frozen=True)
class AgentMessageStart:
    session_id: str


@dataclass(frozen=True)
class AgentMessageDelta:
    session_id: str
    text: str
    replayed: bool = False


@dataclass(frozen=True)
class AgentThoughtDelta:
    session_id: str
    text: str
    replayed: bool = False


@dataclass(frozen=True)
class AgentMessageComplete:
    session_id: str
    stop_reason: str


@dataclass(frozen=True)
class ToolCallStart:
    session_id: str
    tool_call_id: str
    title: str
    raw_input: Any = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolCallUpdate:
    session_id: str
    tool_call_id: str
    title: str
    status: str
    raw_input: Any = None
    raw_output: Any = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolCallComplete:
    session_id: str
    tool_call_id: str
    title: str
    raw_output: Any = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolFailure:
    session_id: str
    tool_call_id: str
    title: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PlanUpdate:
    session_id: str
    steps: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class PermissionRequest:
    request_id: int | str
    session_id: str
    tool_call: dict[str, Any]
    options: tuple[ACPOption, ...]

    @property
    def title(self) -> str:
        return str(
            self.tool_call.get("title")
            or self.tool_call.get("name")
            or self.tool_call.get("kind")
            or "Kilo tool action"
        )

    @property
    def operation(self) -> str:
        return str(
            self.tool_call.get("kind")
            or self.tool_call.get("name")
            or "kilo_tool"
        )


@dataclass(frozen=True)
class SessionUpdate:
    session_id: str
    update_kind: str
    data: dict[str, Any]
    replayed: bool = False


@dataclass(frozen=True)
class SessionStatus:
    session_id: str
    status: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class UsageUpdate:
    """Context-window usage reported by Kilo after a prompt."""

    session_id: str
    used: int = 0
    size: int = 0


@dataclass(frozen=True)
class RuntimeErrorEvent:
    session_id: str
    error: ACPErrorInfo


@dataclass(frozen=True)
class TaskCancelled:
    session_id: str
    reason: str = "cancelled"


@dataclass(frozen=True)
class TaskCompleted:
    session_id: str
    stop_reason: str


ACPEvent: TypeAlias = (
    AgentMessageStart
    | AgentMessageDelta
    | AgentThoughtDelta
    | AgentMessageComplete
    | ToolCallStart
    | ToolCallUpdate
    | ToolCallComplete
    | ToolFailure
    | PlanUpdate
    | PermissionRequest
    | SessionUpdate
    | SessionStatus
    | RuntimeErrorEvent
    | TaskCancelled
    | TaskCompleted
)


@dataclass(frozen=True)
class ACPCapabilities:
    protocol_version: int
    agent_name: str
    runtime_version: str
    load_session: bool
    list_sessions: bool
    close_session: bool
    fork_session: bool
    set_mode: bool
    auth_status: bool
    raw_agent: dict[str, Any] = field(default_factory=dict)
    auth_methods: tuple[ACPAuthMethod, ...] = ()


@dataclass(frozen=True)
class ACPHealth:
    connected: bool
    initialized: bool
    process_id: int | None
    protocol_version: int | None
    runtime_version: str
    auth_status: str
    error: str = ""
    diagnostics: str = ""
    uptime_seconds: float = 0.0
    session_count: int = 0
    pending_permissions: int = 0
    task_state: str = "idle"
    last_error: str = ""
    reconnect_count: int = 0


@dataclass(frozen=True)
class ACPPromptResult:
    session_id: str
    stop_reason: str
    elapsed_seconds: float
    first_event_seconds: float | None

    @property
    def exit_code(self) -> int:
        return 0 if self.stop_reason == "end_turn" else 1


@dataclass
class _SessionState:
    cwd: str
    result: dict[str, Any]
    selected_mode: str = ""
    selected_model: str = ""
    created_at: float = 0.0
    last_used_at: float = 0.0
    status: str = "active"


class KiloACPClient:
    """ACP v1 lifecycle and structured events; all blocking calls belong off the UI thread."""

    def __init__(
        self,
        binary: str = "kilo",
        *,
        startup_timeout: float = 90.0,
        request_timeout: float = 120.0,
        prompt_timeout: float = 1800.0,
        cancel_grace_period: float = 8.0,
        on_event: Callable[[ACPEvent], None] | None = None,
        on_permission: Callable[[PermissionRequest], None] | None = None,
    ) -> None:
        self.binary = binary
        self.startup_timeout = startup_timeout
        self.request_timeout = request_timeout
        self.prompt_timeout = prompt_timeout
        self.cancel_grace_period = cancel_grace_period
        self.on_event = on_event
        self.on_permission = on_permission
        self.process: Any | None = None
        self.transport: ACPTransport | None = None
        self.capabilities: ACPCapabilities | None = None
        self.agent_capabilities: dict[str, Any] = {}
        self.agent_info: dict[str, Any] = {}
        self.auth_status = "unknown"
        self.current_session_id = ""
        self.cwd = ""
        self._sessions: dict[str, _SessionState] = {}
        self._permissions: dict[int | str, PermissionRequest] = {}
        self._replay_sessions: set[str] = set()
        self._lock = threading.RLock()
        self._prompt_request: ACPRequest | None = None
        self._prompt_session_id = ""
        self._prompt_cancelled = False
        self._cancel_requested_at: float | None = None
        self._cancel_timer: threading.Timer | None = None
        self._prompt_started_at: float | None = None
        self._first_event_seconds: float | None = None
        self._first_progress_seconds: float | None = None
        self._last_progress_at: float | None = None
        self._last_progress_type = ""
        self._first_reasoning_seconds: float | None = None
        self._first_reasoning_at: float | None = None
        self._last_reasoning_at: float | None = None
        self._reasoning_event_count = 0
        self._assistant_event_count = 0
        self._first_assistant_seconds: float | None = None
        self._first_tool_call_seconds: float | None = None
        self._tool_call_started_count = 0
        self._tool_update_event_count = 0
        self._tool_completed_count = 0
        self._tool_failed_count = 0
        self._tool_running_since: dict[str, float] = {}
        self._tool_wait_seconds = 0.0
        self._timeout_reason = ""
        self._prompt_cancel_event = threading.Event()
        self.timings: dict[str, float] = {}
        self._lifecycle_lock = threading.RLock()
        self._process_started_at: float | None = None
        self._last_error = ""
        self._reconnect_count = 0
        self._recovery_count = 0
        self._last_recovery: dict[str, Any] = {}
        self._last_resource_plan: dict[str, Any] = {}
        self._tool_call_event_count = 0
        self._last_permission_decision = ""
        self._last_event_at: float | None = None
        self._last_event_type = ""
        self._prompt_policy: PromptTimeoutPolicy = PromptTimeoutPolicy.agent()
        self._task_state = "idle"
        self._task_history: list[dict[str, Any]] = []

    @property
    def connected(self) -> bool:
        transport = self.transport
        return transport is not None and transport.is_open

    @property
    def initialized(self) -> bool:
        return self.connected and self.capabilities is not None

    def connect(self, cwd: str) -> None:
        with self._lifecycle_lock:
            if self.connected:
                return
            if self.transport is not None:
                self.shutdown()
            working_directory = str(Path(cwd).resolve())
            started = time.perf_counter()
            process = launch_acp_process(self.binary, cwd=working_directory)
            try:
                transport = ACPTransport(
                    process,
                    on_notification=self._on_notification,
                    on_server_request=self._on_server_request,
                )
            except Exception:
                process.kill()
                process.wait(timeout=5)
                raise
            self.process = process
            self.transport = transport
            self.cwd = working_directory
            self._process_started_at = time.monotonic()
            self._last_error = ""
            self._task_state = "idle"
            self.timings["process_start"] = time.perf_counter() - started

    def initialize(self) -> ACPCapabilities:
        transport = self._require_transport()
        started = time.perf_counter()
        try:
            result = transport.request(
                "initialize",
                {
                    "protocolVersion": 1,
                    "clientCapabilities": {},
                    "clientInfo": {"name": "KALI IDE", "version": "0.2.0"},
                },
                timeout=self.startup_timeout,
            )
            if not isinstance(result, dict):
                raise KiloACPError("Kilo ACP initialize returned a non-object response")
            version = result.get("protocolVersion")
            if version != 1:
                raise KiloACPError(
                    f"Kilo ACP protocol version {version!r} is not supported; KALI requires ACP v1."
                )
            capabilities = result.get("agentCapabilities")
            if not isinstance(capabilities, dict):
                raise KiloACPError("Kilo ACP did not return agent capabilities")
            agent_info = result.get("agentInfo")
            if not isinstance(agent_info, dict):
                agent_info = {}
            auth_methods_payload = result.get("authMethods", [])
            auth_methods = self._parse_auth_methods(auth_methods_payload)
            validate_initialize_result(result)
            self.agent_capabilities = capabilities
            self.agent_info = agent_info
            self.capabilities = ACPCapabilities(
                protocol_version=1,
                agent_name=str(agent_info.get("name", "Kilo")),
                runtime_version=str(agent_info.get("version", "")),
                load_session=bool(capabilities.get("loadSession", False)),
                list_sessions=self._supports(capabilities.get("sessionCapabilities"), "list"),
                close_session=self._supports(capabilities.get("sessionCapabilities"), "close"),
                fork_session=self._supports(capabilities.get("sessionCapabilities"), "fork"),
                set_mode=(
                    self._supports(capabilities.get("sessionCapabilities"), "setMode")
                    or self._supports(capabilities.get("sessionCapabilities"), "modes")
                ),
                auth_status=self._auth_status_supported(result, capabilities),
                raw_agent=dict(capabilities),
                auth_methods=auth_methods,
            )
            self.auth_status = "unknown"
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            self.shutdown()
            raise
        self.timings["initialize"] = time.perf_counter() - started
        return self.capabilities

    def authenticate(self, method_id: str) -> dict[str, Any]:
        capabilities = self.get_capabilities()
        method = next((item for item in capabilities.auth_methods if item.method_id == method_id), None)
        if method is None:
            raise ACPUnsupportedOperation(f"Authentication method was not advertised: {method_id}")
        if method.kind.lower() == "terminal":
            raise ACPUnsupportedOperation(
                "This authentication method requires an interactive terminal. "
                "Run `kilo auth login` and retry."
            )
        if method.kind.lower() != "agent":
            raise ACPUnsupportedOperation(
                "Kilo did not identify this authentication method as agent-handled; "
                "KALI will not send it over ACP."
            )
        result = self._request("authenticate", {"methodId": method_id})
        if not isinstance(result, dict):
            raise KiloACPError("Kilo ACP authenticate returned an invalid response")
        if result.get("authenticated") is False or result.get("success") is False:
            self.auth_status = "unauthenticated"
            raise KiloACPAuthenticationRequired("Kilo did not confirm authentication.")
        self.auth_status = "authenticated"
        return result

    def get_auth_status(self) -> dict[str, Any] | None:
        capabilities = self.get_capabilities()
        if not capabilities.auth_status:
            return None
        result = self._request("auth/status", {})
        if not isinstance(result, dict):
            raise KiloACPError("Kilo ACP auth/status returned an invalid response")
        status = result.get("status")
        if isinstance(status, str):
            self.auth_status = status
        elif result.get("authenticated") is True:
            self.auth_status = "authenticated"
        elif result.get("authenticated") is False:
            self.auth_status = "unauthenticated"
        return result

    def create_session(
        self, cwd: str, *, mcp_servers: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        self._require_initialized()
        working_directory = str(Path(cwd).resolve())
        started = time.perf_counter()
        result = self._request(
            "session/new",
            {"cwd": working_directory, "mcpServers": list(mcp_servers or [])},
        )
        state = self._register_session(result, working_directory)
        self.current_session_id = self._session_id(result)
        self.timings["session_new"] = time.perf_counter() - started
        return dict(state.result)

    def load_session(
        self,
        session_id: str,
        cwd: str,
        *,
        replay_events: bool = False,
        mcp_servers: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not self.get_capabilities().load_session:
            raise ACPUnsupportedOperation("Kilo did not advertise session/load support")
        if (
            not replay_events
            and self.current_session_id == session_id
            and session_id in self._sessions
        ):
            return dict(self._sessions[session_id].result)
        working_directory = str(Path(cwd).resolve())
        started = time.perf_counter()
        if replay_events:
            with self._lock:
                self._replay_sessions.add(session_id)
        try:
            result = self._request(
                "session/load",
                {
                    "sessionId": session_id,
                    "cwd": working_directory,
                    "mcpServers": list(mcp_servers or []),
                },
            )
        finally:
            with self._lock:
                self._replay_sessions.discard(session_id)
        state = self._register_session(result, working_directory, expected_id=session_id)
        self.current_session_id = session_id
        self.timings["session_load"] = time.perf_counter() - started
        return dict(state.result)

    def send_prompt(
        self,
        session_id: str,
        prompt: str,
        *,
        timeout: float | None = None,
        policy: PromptTimeoutPolicy | None = None,
    ) -> ACPPromptResult:
        transport = self._require_initialized()
        if session_id not in self._sessions:
            raise KiloACPError(f"Kilo session is not open: {session_id}")
        effective = policy or self._default_prompt_policy()
        if timeout is not None:
            effective = PromptTimeoutPolicy(
                name=effective.name,
                first_event_timeout=min(effective.first_event_timeout, float(timeout)),
                stall_timeout=min(effective.stall_timeout, float(timeout)),
                prompt_timeout=float(timeout),
            )
        with self._lock:
            active = self._prompt_request
            if active is not None and not active.future.done():
                raise KiloACPBusy(
                    "A Kilo prompt is already running; wait for it to finish or cancel it first."
                )
        started = time.perf_counter()
        self._first_event_seconds = None
        self._first_progress_seconds = None
        self._first_reasoning_seconds = None
        self._first_reasoning_at = None
        self._last_reasoning_at = None
        self._reasoning_event_count = 0
        self._assistant_event_count = 0
        self._first_assistant_seconds = None
        self._first_tool_call_seconds = None
        self._tool_call_started_count = 0
        self._tool_update_event_count = 0
        self._tool_completed_count = 0
        self._tool_failed_count = 0
        self._tool_running_since = {}
        self._tool_wait_seconds = 0.0
        self._timeout_reason = ""
        self._prompt_started_at = started
        self._prompt_cancel_event.clear()
        with self._lock:
            self._prompt_cancelled = False
            self._prompt_session_id = session_id
            self._cancel_requested_at = None
            self._last_event_at = started
            self._last_event_type = "AgentMessageStart"
            self._last_progress_at = started
            self._last_progress_type = "waiting_for_model"
            self._prompt_policy = effective
            self._task_state = "running"
            session_state = self._sessions.get(session_id)
            if session_state is not None:
                session_state.last_used_at = time.monotonic()
        self._emit(AgentMessageStart(session_id))
        try:
            handle = transport.request_async(
                "session/prompt",
                {
                    "sessionId": session_id,
                    "prompt": [{"type": "text", "text": prompt}],
                },
            )
        except Exception:
            with self._lock:
                self._prompt_session_id = ""
                self._prompt_cancelled = False
                self._cancel_requested_at = None
            raise
        with self._lock:
            self._prompt_request = handle
            cancel_pending = self._prompt_cancelled
        if cancel_pending:
            self._dispatch_prompt_cancel(session_id, handle)
        try:
            timed_out_stage = self._wait_for_prompt(handle, started, effective)
            if timed_out_stage == "cancelled":
                if not handle.future.done():
                    handle.cancel()
                timed_out_stage = ""
            if timed_out_stage:
                self._handle_prompt_timeout(
                    session_id, handle, effective, timed_out_stage, started
                )
            result = handle.future.result()
            if not isinstance(result, dict):
                raise KiloACPError("Kilo ACP session/prompt returned an invalid response")
            try:
                result = validate_prompt_result(result)
            except ACPValidationError as exc:
                raise KiloACPError(str(exc)) from exc
            stop_reason = str(result.get("stopReason", ""))
            self._emit(AgentMessageComplete(session_id, stop_reason))
            if stop_reason == "cancelled" or self._prompt_cancelled:
                self._record_cancel_latency()
                self._set_task_state("cancelled", session_id, stop_reason or "cancelled")
                self._emit(TaskCancelled(session_id, stop_reason or "cancelled"))
            else:
                self._set_task_state("completed", session_id, stop_reason)
                self._emit(TaskCompleted(session_id, stop_reason))
            return ACPPromptResult(
                session_id=session_id,
                stop_reason=stop_reason,
                elapsed_seconds=time.perf_counter() - started,
                first_event_seconds=self._first_event_seconds,
            )
        except KiloACPPromptTimeout:
            raise
        except ACPRequestCancelled as exc:
            if not self._prompt_cancelled:
                self._emit(
                    RuntimeErrorEvent(session_id, ACPErrorInfo(None, str(exc)))
                )
                raise
            self._record_cancel_latency()
            self._set_task_state("cancelled", session_id, "request cancelled")
            self._emit(TaskCancelled(session_id))
            return ACPPromptResult(
                session_id=session_id,
                stop_reason="cancelled",
                elapsed_seconds=time.perf_counter() - started,
                first_event_seconds=self._first_event_seconds,
            )
        except ACPRequestTimeout as exc:
            with self._lock:
                self._prompt_cancelled = True
                transport = self.transport
            if transport is not None and transport.is_open:
                try:
                    transport.notify("session/cancel", {"sessionId": session_id})
                except ACPTransportError:
                    pass
                transport.close(graceful_timeout=1.0)
            self._record_cancel_latency()
            info = self._error_info(exc)
            self._last_error = info.message
            self._set_task_state("timeout", session_id, info.message)
            self._emit(RuntimeErrorEvent(session_id, info))
            raise
        except ACPRemoteError as exc:
            auth_error = self._authentication_error(exc)
            self._last_error = str(auth_error or exc)
            self._set_task_state("failed", session_id, self._last_error)
            if auth_error is not None:
                self.auth_status = "unauthenticated"
                self._emit(RuntimeErrorEvent(session_id, self._error_info(auth_error)))
                raise auth_error from exc
            self._emit(RuntimeErrorEvent(session_id, self._error_info(exc)))
            raise
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            self._set_task_state("failed", session_id, self._last_error)
            self._emit(RuntimeErrorEvent(session_id, self._error_info(exc)))
            raise
        finally:
            with self._lock:
                if self._prompt_request is handle:
                    self._prompt_request = None
                    self._prompt_session_id = ""
                    self._prompt_cancelled = False
                    self._prompt_cancel_event.clear()
                timer = self._cancel_timer
                self._cancel_timer = None
            if timer is not None:
                timer.cancel()

    def _wait_for_prompt(
        self,
        handle: ACPRequest,
        started: float,
        policy: PromptTimeoutPolicy,
    ) -> str:
        """Block until the prompt finishes or a timeout stage is hit.

        Only meaningful progress (assistant text, tool-call lifecycle, plan
        updates) satisfies the first-response budget and resets the stall
        timer. Reasoning deltas are counted and timed separately; session
        metadata and bookkeeping updates do not count as model progress.
        """
        deadline = started + policy.prompt_timeout
        while not handle.future.done():
            now = time.perf_counter()
            if self._prompt_cancel_event.is_set():
                return "cancelled"
            if now >= deadline:
                return "prompt_timeout"
            with self._lock:
                first_progress_seconds = self._first_progress_seconds
                last_progress_at = self._last_progress_at
            if first_progress_seconds is None and (now - started) > policy.first_event_timeout:
                return "first_event_timeout"
            if (
                first_progress_seconds is not None
                and last_progress_at is not None
                and (now - last_progress_at) > policy.stall_timeout
            ):
                return "stalled"
            remaining = deadline - now
            time.sleep(min(0.25, max(0.01, remaining)))
        return ""

    def _handle_prompt_timeout(
        self,
        session_id: str,
        handle: ACPRequest,
        policy: PromptTimeoutPolicy,
        stage: str,
        started: float,
    ) -> None:
        now = time.perf_counter()
        elapsed = now - started
        with self._lock:
            last_event_at = self._last_progress_at or self._last_event_at
            last_event_type = self._last_progress_type or self._last_event_type
            reasoning_events = self._reasoning_event_count
            self._prompt_cancelled = True
            self._timeout_reason = stage
            transport = self.transport
        last_event_age = None if last_event_at is None else max(0.0, now - last_event_at)
        handle.cancel()
        if transport is not None and transport.is_open:
            try:
                transport.notify("session/cancel", {"sessionId": session_id})
            except ACPTransportError:
                pass
            transport.close(graceful_timeout=1.0)
        self._record_cancel_latency()
        message = (
            f"Kilo prompt timed out ({stage}) after {elapsed:.1f}s "
            f"[policy={policy.name}, first_event={policy.first_event_timeout:.0f}s, "
            f"stall={policy.stall_timeout:.0f}s, total={policy.prompt_timeout:.0f}s, "
            f"reasoning_events={reasoning_events}"
            + (
                f", last_event={last_event_type or 'none'}"
                f" {last_event_age:.1f}s ago"
                if last_event_age is not None
                else ""
            )
            + "]"
        )
        error = KiloACPPromptTimeout(
            message,
            stage=stage,
            elapsed=elapsed,
            last_event_age=last_event_age,
            last_event_type=last_event_type,
            session_id=session_id,
            policy=policy.name,
        )
        self._last_error = message
        self._set_task_state("timeout", session_id, message)
        self._emit(RuntimeErrorEvent(session_id, self._error_info(error)))
        raise error

    def ensure_session(
        self,
        session_id: str,
        cwd: str,
        *,
        mcp_servers: list[dict[str, Any]] | None = None,
        replay_events: bool = False,
    ) -> dict[str, Any]:
        """Return a usable session, recovering by load or recreate if needed."""
        if session_id and session_id in self._sessions:
            return dict(self._sessions[session_id].result)
        if session_id:
            try:
                loaded = self.load_session(
                    session_id,
                    cwd,
                    replay_events=replay_events,
                    mcp_servers=mcp_servers,
                )
                with self._lock:
                    self._last_recovery = {
                        "requested_session_id": session_id,
                        "active_session_id": str(loaded.get("sessionId", session_id)),
                        "action": "loaded",
                        "reason": "",
                    }
                return loaded
            except Exception as exc:
                failure = f"{type(exc).__name__}: {exc}"
                with self._lock:
                    self._recovery_count += 1
                    self._last_error = f"session recovery failed: {failure}"
                self._emit(
                    RuntimeErrorEvent(
                        session_id,
                        ACPErrorInfo(None, f"Session restore failed; starting a replacement session: {failure}"),
                    )
                )
        created = self.create_session(cwd, mcp_servers=mcp_servers)
        active = str(created.get("sessionId", ""))
        with self._lock:
            self._last_recovery = {
                "requested_session_id": session_id,
                "active_session_id": active,
                "action": "recreated" if session_id else "created",
                "reason": str(self._last_error if session_id else ""),
            }
        return created

    def diagnostics(self) -> dict[str, Any]:
        """Copyable, secret-free snapshot of the ACP client state."""
        with self._lock:
            caps = self.capabilities
            now = time.perf_counter()
            session_state = self._sessions.get(self._prompt_session_id or self.current_session_id)
            reasoning_duration = None
            if self._first_reasoning_at is not None and self._last_reasoning_at is not None:
                reasoning_duration = max(0.0, self._last_reasoning_at - self._first_reasoning_at)
            tool_wait = self._tool_wait_seconds + sum(
                max(0.0, now - started) for started in self._tool_running_since.values()
            )
            return {
                "connected": self.connected,
                "initialized": self.initialized,
                "runtime_version": caps.runtime_version if caps else "",
                "protocol_version": caps.protocol_version if caps else None,
                "auth_status": self.auth_status,
                "session_id": self.current_session_id or self._prompt_session_id,
                "selected_model": session_state.selected_model if session_state else "",
                "task_state": self._task_state,
                "last_error": self._last_error,
                "last_event_type": self._last_event_type,
                "seconds_since_last_event": (
                    None if self._last_event_at is None else round(now - self._last_event_at, 2)
                ),
                "first_response_seconds": (
                    None
                    if self._first_progress_seconds is None
                    else round(self._first_progress_seconds, 3)
                ),
                "first_meaningful_progress_seconds": (
                    None
                    if self._first_progress_seconds is None
                    else round(self._first_progress_seconds, 3)
                ),
                "first_reasoning_seconds": (
                    None
                    if self._first_reasoning_seconds is None
                    else round(self._first_reasoning_seconds, 3)
                ),
                "reasoning_event_count": self._reasoning_event_count,
                "reasoning_duration_seconds": (
                    None if reasoning_duration is None else round(reasoning_duration, 3)
                ),
                "seconds_since_last_reasoning": (
                    None if self._last_reasoning_at is None else round(now - self._last_reasoning_at, 2)
                ),
                "assistant_message_event_count": self._assistant_event_count,
                "first_assistant_seconds": self._first_assistant_seconds,
                "first_tool_call_seconds": self._first_tool_call_seconds,
                "tool_call_started_count": self._tool_call_started_count,
                "tool_update_event_count": self._tool_update_event_count,
                "tool_completed_count": self._tool_completed_count,
                "tool_failed_count": self._tool_failed_count,
                "tool_lifecycle_event_count": (
                    self._tool_call_started_count
                    + self._tool_update_event_count
                    + self._tool_completed_count
                    + self._tool_failed_count
                ),
                "tool_wait_seconds": round(tool_wait, 3),
                "last_progress_type": self._last_progress_type,
                "seconds_since_last_progress": (
                    None
                    if self._last_progress_at is None
                    else round(now - self._last_progress_at, 2)
                ),
                "pending_permissions": len(self._permissions),
                "reconnect_count": self._reconnect_count,
                "recovery_count": self._recovery_count,
                "last_recovery": dict(self._last_recovery),
                "resource_plan": dict(self._last_resource_plan),
                "tool_call_events": self._tool_call_event_count,
                "last_permission_decision": self._last_permission_decision,
                "provider": (
                    str(session_state.selected_model).split("/", 1)[0]
                    if session_state is not None and session_state.selected_model
                    else ""
                ),
                "timeout_reason": self._timeout_reason,
                "timings": dict(self.timings),
                "policy": self._prompt_policy.name,
            }

    def _default_prompt_policy(self) -> PromptTimeoutPolicy:
        """Agent policy bounded by the client's configured prompt timeout."""
        base = PromptTimeoutPolicy.agent()
        if self.prompt_timeout >= base.prompt_timeout:
            return base
        half = max(0.01, self.prompt_timeout / 2.0)
        return PromptTimeoutPolicy(
            name="agent",
            first_event_timeout=min(base.first_event_timeout, half),
            stall_timeout=min(base.stall_timeout, half),
            prompt_timeout=self.prompt_timeout,
        )

    def cancel_prompt(self) -> None:
        with self._lock:
            session_id = self._prompt_session_id
            request = self._prompt_request
            if not session_id:
                return
            self._prompt_cancelled = True
            self._prompt_cancel_event.set()
            self._task_state = "cancelling"
            if self._cancel_requested_at is None:
                self._cancel_requested_at = time.perf_counter()
            if request is None:
                return
            if self._cancel_timer is not None:
                self._cancel_timer.cancel()
                self._cancel_timer = None
        self._dispatch_prompt_cancel(session_id, request)

    def _dispatch_prompt_cancel(self, session_id: str, request: ACPRequest) -> None:
        transport = self.transport
        try:
            if transport is not None and transport.is_open:
                transport.notify("session/cancel", {"sessionId": session_id})
        except ACPTransportError:
            request.cancel()
            if transport is not None:
                transport.close(graceful_timeout=1.0)
            return
        timer = threading.Timer(
            self.cancel_grace_period, self._force_cancel_prompt, args=(request,)
        )
        timer.daemon = True
        with self._lock:
            if self._prompt_request is request:
                self._cancel_timer = timer
                timer.start()

    def set_mode(self, session_id: str, mode_id: str) -> dict[str, Any]:
        state = self._session(session_id)
        option = self._config_option(state.result, "mode")
        if option is not None:
            self._ensure_option_value(option, mode_id, "mode")
            result = self._request(
                "session/set_config_option",
                {"sessionId": session_id, "configId": "mode", "value": mode_id},
            )
        else:
            mode_ids = self._available_mode_ids(state.result)
            if not mode_ids and not self.get_capabilities().set_mode:
                raise ACPUnsupportedOperation("Kilo did not advertise session mode support")
            if mode_ids and mode_id not in mode_ids:
                raise KiloACPError(f"The requested Kilo mode is not available: {mode_id}")
            result = self._request(
                "session/set_mode", {"sessionId": session_id, "modeId": mode_id}
            )
        if isinstance(result, dict):
            state.result.update(result)
        state.selected_mode = mode_id
        return dict(state.result)

    def set_model(self, session_id: str, model_id: str) -> dict[str, Any]:
        if not model_id:
            return dict(self._session(session_id).result)
        state = self._session(session_id)
        option = self._config_option(state.result, "model")
        if option is None:
            raise ACPUnsupportedOperation("Kilo did not expose a selectable model")
        self._ensure_option_value(option, model_id, "model")
        if option.get("currentValue") != model_id:
            result = self._request(
                "session/set_config_option",
                {"sessionId": session_id, "configId": "model", "value": model_id},
            )
            if isinstance(result, dict):
                state.result.update(result)
        state.selected_model = model_id
        return dict(state.result)

    def selected_model(self, session_id: str) -> str:
        state = self._sessions.get(session_id)
        return state.selected_model if state is not None else ""

    def note_resource_plan(self, plan: dict[str, Any]) -> None:
        with self._lock:
            self._last_resource_plan = dict(plan)

    def list_sessions(self, cwd: str) -> list[dict[str, Any]]:
        if not self.get_capabilities().list_sessions:
            raise ACPUnsupportedOperation("Kilo did not advertise session/list support")
        working_directory = str(Path(cwd).resolve())
        sessions: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            params: dict[str, Any] = {"cwd": working_directory}
            if cursor is not None:
                params["cursor"] = cursor
            result = self._request("session/list", params)
            if not isinstance(result, dict) or not isinstance(result.get("sessions"), list):
                raise KiloACPError("Kilo ACP session/list returned an invalid response")
            sessions.extend(
                item for item in result["sessions"] if isinstance(item, dict)
            )
            next_cursor = result.get("nextCursor")
            if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
                return sessions
            seen_cursors.add(next_cursor)
            cursor = next_cursor

    def close_session(self, session_id: str) -> None:
        if not self.get_capabilities().close_session:
            raise ACPUnsupportedOperation("Kilo did not advertise session/close support")
        self._request("session/close", {"sessionId": session_id})
        self._sessions.pop(session_id, None)
        if self.current_session_id == session_id:
            self.current_session_id = ""

    def fork_session(self, session_id: str, cwd: str) -> dict[str, Any]:
        if not self.get_capabilities().fork_session:
            raise ACPUnsupportedOperation("Kilo did not advertise session/fork support")
        result = self._request(
            "session/fork",
            {"sessionId": session_id, "cwd": str(Path(cwd).resolve())},
        )
        if not isinstance(result, dict) or not self._session_id(result):
            raise KiloACPError("Kilo ACP session/fork did not return a session ID")
        self._register_session(result, str(Path(cwd).resolve()))
        self.current_session_id = self._session_id(result)
        return result

    def resolve_permission(self, request_id: int | str, option_id: str | None) -> None:
        with self._lock:
            request = self._permissions.pop(request_id, None)
        if request is None:
            raise KiloACPError(f"Unknown or expired Kilo permission request: {request_id}")
        offered = {option.option_id for option in request.options}
        outcome = (
            {"outcome": "selected", "optionId": option_id}
            if option_id and option_id in offered
            else {"outcome": "cancelled"}
        )
        with self._lock:
            self._last_permission_decision = str(option_id or "cancelled")
        transport = self._require_transport()
        transport.respond(request_id, result={"outcome": outcome})

    def get_capabilities(self) -> ACPCapabilities:
        if self.capabilities is None:
            raise KiloACPError("Kilo ACP has not been initialized")
        return self.capabilities

    def get_health(self) -> ACPHealth:
        process = self.process
        transport = self.transport
        is_connected = transport is not None and transport.is_open
        error = ""
        if transport is not None and transport.error is not None:
            error = str(transport.error)
        with self._lock:
            uptime = (
                max(0.0, time.monotonic() - self._process_started_at)
                if is_connected and self._process_started_at is not None
                else 0.0
            )
            session_count = len(self._sessions)
            pending_permissions = len(self._permissions)
            task_state = self._task_state
            last_error = self._last_error
            reconnect_count = self._reconnect_count
        return ACPHealth(
            connected=is_connected,
            initialized=self.initialized,
            process_id=getattr(process, "pid", None) if process is not None else None,
            protocol_version=self.capabilities.protocol_version if self.capabilities else None,
            runtime_version=self.capabilities.runtime_version if self.capabilities else "",
            auth_status=self.auth_status,
            error=error or last_error,
            diagnostics=transport.stderr_tail if transport is not None else "",
            uptime_seconds=uptime,
            session_count=session_count,
            pending_permissions=pending_permissions,
            task_state=task_state,
            last_error=last_error,
            reconnect_count=reconnect_count,
        )

    def is_alive(self) -> bool:
        """True when the process is connected and the ACP handshake completed."""
        return self.initialized

    def pending_permissions(self) -> list[PermissionRequest]:
        with self._lock:
            return list(self._permissions.values())

    def sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "session_id": session_id,
                    "cwd": state.cwd,
                    "created_at": state.created_at,
                    "last_used_at": state.last_used_at,
                    "status": state.status,
                    "selected_mode": state.selected_mode,
                    "selected_model": state.selected_model,
                }
                for session_id, state in self._sessions.items()
            ]

    def task_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self._task_state,
                "session_id": self._prompt_session_id,
                "cancelled": self._prompt_cancelled,
                "elapsed_seconds": (
                    max(0.0, time.perf_counter() - self._prompt_started_at)
                    if self._prompt_started_at is not None and self._task_state in {"running", "cancelling"}
                    else 0.0
                ),
                "history": list(self._task_history[-10:]),
            }

    def _set_task_state(self, state: str, session_id: str = "", detail: str = "") -> None:
        with self._lock:
            self._task_state = state
            if state != "cancelling":
                self._task_history.append(
                    {
                        "state": state,
                        "session_id": session_id,
                        "detail": detail,
                        "finished_at": time.monotonic(),
                    }
                )
                if len(self._task_history) > 50:
                    self._task_history = self._task_history[-50:]

    def recover(self, cwd: str, session_id: str = "") -> ACPCapabilities:
        """Reconnect after a crashed process and optionally restore a session."""
        capabilities = self.reconnect(cwd)
        with self._lock:
            self._task_state = "recovered" if not session_id else "recovering_session"
        if session_id and capabilities.load_session:
            try:
                self.load_session(session_id, cwd)
            except Exception as exc:
                self._last_error = f"{type(exc).__name__}: {exc}"
            finally:
                self._set_task_state("recovered", session_id, "session restored")
        return capabilities

    def shutdown(self) -> None:
        with self._lock:
            timer = self._cancel_timer
            self._cancel_timer = None
            transport = self.transport
            process = self.process
            self.transport = None
            self.process = None
            self.capabilities = None
            self.auth_status = "unknown"
            self._prompt_request = None
            self._prompt_session_id = ""
            self._prompt_cancelled = False
            self._cancel_requested_at = None
            self._permissions.clear()
            self._sessions.clear()
            self.current_session_id = ""
            self.cwd = ""
            self._process_started_at = None
            if self._task_state in {"running", "cancelling"}:
                self._task_state = "stopped"
        if timer is not None:
            timer.cancel()
        if transport is not None:
            transport.close()
        elif process is not None:
            try:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=2)
            except Exception:
                pass

    def reconnect(self, cwd: str) -> ACPCapabilities:
        self.shutdown()
        try:
            self.connect(cwd)
            return self.initialize()
        finally:
            with self._lock:
                self._reconnect_count += 1

    def _on_notification(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        params = message.get("params", {})
        try:
            parse_rpc_envelope(message)
            if method == "session/update":
                validate_session_update(params)
        except ACPValidationError as exc:
            session_id = (
                str(params.get("sessionId", self.current_session_id))
                if isinstance(params, dict)
                else self.current_session_id
            )
            self._emit(
                RuntimeErrorEvent(
                    session_id,
                    ACPErrorInfo(exc.code, exc.message, {"path": exc.path} if exc.path else None),
                )
            )
            return
        if method != "session/update" or not isinstance(params, dict):
            return
        update = params.get("update")
        if not isinstance(update, dict):
            return
        session_id = str(params.get("sessionId", self.current_session_id))
        with self._lock:
            replayed = session_id in self._replay_sessions
        for event in self._map_update(session_id, update, replayed):
            self._emit(event)

    def _on_server_request(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        params = message.get("params", {})
        request_id = message.get("id")
        if method != "session/request_permission":
            self._require_transport().respond(
                request_id,
                error={"code": -32601, "message": f"Unsupported client method: {method}"},
            )
            return
        if not isinstance(params, dict) or not self._valid_id(request_id):
            self._require_transport().respond(
                request_id,
                error={"code": -32602, "message": "Malformed permission request"},
            )
            return
        try:
            parse_rpc_envelope(message)
            validate_permission_request(params)
        except ACPValidationError as exc:
            self._require_transport().respond(
                request_id,
                error={"code": exc.code, "message": exc.message},
            )
            return
        tool_call = params.get("toolCall")
        options = params.get("options")
        permission = PermissionRequest(
            request_id=request_id,
            session_id=str(params.get("sessionId", self.current_session_id)),
            tool_call=dict(tool_call),
            options=tuple(
                ACPOption.from_payload(option)
                for option in options
                if isinstance(option, dict) and option.get("optionId")
            ),
        )
        with self._lock:
            self._permissions[request_id] = permission
        self._emit(permission)
        if self.on_permission is None:
            self.resolve_permission(request_id, None)
            return
        try:
            self.on_permission(permission)
        except Exception:
            # A failing UI callback must never leave the turn waiting for a
            # permission answer or tear down the ACP reader thread.
            try:
                self.resolve_permission(request_id, None)
            except Exception:
                pass

    def _map_update(
        self, session_id: str, update: dict[str, Any], replayed: bool
    ) -> list[ACPEvent]:
        kind = str(update.get("sessionUpdate", "unknown"))
        if kind == "agent_message_chunk":
            content = update.get("content")
            text = content.get("text", "") if isinstance(content, dict) else ""
            return [AgentMessageDelta(session_id, str(text), replayed)]
        if kind == "agent_thought_chunk":
            content = update.get("content")
            text = content.get("text", "") if isinstance(content, dict) else ""
            return [AgentThoughtDelta(session_id, str(text), replayed)]
        if kind in {"tool_call", "tool_call_update"}:
            tool_call_id = str(update.get("toolCallId", ""))
            title = str(update.get("title", update.get("name", "Tool")))
            status = str(update.get("status", "in_progress")).lower()
            raw_input = update.get("rawInput")
            raw_output = update.get("rawOutput")
            if status in {"failed", "error"} or update.get("error"):
                message = update.get("error")
                if isinstance(message, dict):
                    message = message.get("message", str(message))
                return [
                    ToolFailure(
                        session_id,
                        tool_call_id,
                        title,
                        str(message or "Tool failed"),
                        dict(update),
                    )
                ]
            if status in {"completed", "complete", "done"}:
                return [
                    ToolCallComplete(
                        session_id, tool_call_id, title, raw_output, dict(update)
                    )
                ]
            if kind == "tool_call":
                return [
                    ToolCallStart(
                        session_id, tool_call_id, title, raw_input, dict(update)
                    )
                ]
            return [
                ToolCallUpdate(
                    session_id,
                    tool_call_id,
                    title,
                    status,
                    raw_input,
                    raw_output,
                    dict(update),
                )
            ]
        if kind == "plan":
            entries = update.get("entries", [])
            return [
                PlanUpdate(
                    session_id,
                    tuple(dict(item) for item in entries if isinstance(item, dict))
                    if isinstance(entries, list)
                    else (),
                )
            ]
        if kind == "usage_update":
            try:
                used = int(update.get("used") or 0)
                size = int(update.get("size") or 0)
            except (TypeError, ValueError):
                used, size = 0, 0
            return [UsageUpdate(session_id, max(0, used), max(0, size))]
        if kind == "session_info_update":
            status = str(update.get("status", "updated"))
            return [
                SessionStatus(session_id, status, dict(update)),
                SessionUpdate(session_id, kind, dict(update), replayed),
            ]
        if kind == "current_mode_update":
            mode_id = str(update.get("currentModeId") or update.get("modeId") or "")
            if session_id in self._sessions and mode_id:
                self._sessions[session_id].selected_mode = mode_id
            return [
                SessionStatus(session_id, f"mode:{mode_id}" if mode_id else "mode_updated", dict(update)),
                SessionUpdate(session_id, kind, dict(update), replayed),
            ]
        if kind == "config_option_update":
            if session_id in self._sessions and isinstance(update.get("configOptions"), list):
                self._sessions[session_id].result["configOptions"] = list(update["configOptions"])
            return [SessionUpdate(session_id, kind, dict(update), replayed)]
        return [SessionUpdate(session_id, kind, dict(update), replayed)]

    def _register_session(
        self,
        result: Any,
        cwd: str,
        *,
        expected_id: str = "",
    ) -> _SessionState:
        if not isinstance(result, dict):
            raise KiloACPError("Kilo ACP session operation returned an invalid response")
        try:
            validate_session_result(result, expected_session_id=expected_id)
        except ACPValidationError as exc:
            raise KiloACPError(str(exc)) from exc
        session_id = self._session_id(result) or expected_id
        if not session_id:
            raise KiloACPError("Kilo ACP did not return a session ID")
        if expected_id and session_id != expected_id:
            raise KiloACPError("Kilo ACP loaded a different session than requested")
        now = time.monotonic()
        state = _SessionState(cwd=cwd, result=dict(result), created_at=now, last_used_at=now)
        self._sessions[session_id] = state
        return state

    def _session(self, session_id: str) -> _SessionState:
        try:
            return self._sessions[session_id]
        except KeyError as exc:
            raise KiloACPError(f"Kilo session is not open: {session_id}") from exc

    def _request(self, method: str, params: dict[str, Any]) -> Any:
        transport = self._require_initialized()
        try:
            validate_method_params(method, params, direction="client_request")
        except ACPValidationError as exc:
            raise KiloACPError(str(exc)) from exc
        try:
            return transport.request(method, params, timeout=self.request_timeout)
        except ACPRequestTimeout:
            self.shutdown()
            raise
        except ACPRemoteError as exc:
            auth_error = self._authentication_error(exc)
            if auth_error is not None:
                self.auth_status = "unauthenticated"
                raise auth_error from exc
            raise

    @staticmethod
    def _authentication_error(exc: ACPRemoteError) -> KiloACPAuthenticationRequired | None:
        text = f"{exc.message} {exc.data}".lower()
        if any(
            marker in text
            for marker in (
                "auth_required",
                "authentication",
                "not authenticated",
                "unauthorized",
                "sign in",
                "login required",
            )
        ):
            return KiloACPAuthenticationRequired(
                "Kilo authentication is required. Run `kilo auth login` and retry."
            )
        return None

    def _require_transport(self) -> ACPTransport:
        transport = self.transport
        if transport is None or not transport.is_open:
            error = transport.error if transport is not None else None
            raise error or ACPTransportClosed("Kilo ACP is not connected")
        return transport

    def _require_initialized(self) -> ACPTransport:
        transport = self._require_transport()
        if self.capabilities is None:
            raise KiloACPError("Kilo ACP has not been initialized")
        return transport

    def _emit(self, event: ACPEvent) -> None:
        now = time.perf_counter()
        meaningful = isinstance(
            event,
            (
                AgentMessageDelta,
                ToolCallStart,
                ToolCallUpdate,
                ToolCallComplete,
                ToolFailure,
                PlanUpdate,
            ),
        )
        with self._lock:
            self._last_event_at = now
            self._last_event_type = type(event).__name__
            elapsed = (
                now - self._prompt_started_at
                if self._prompt_started_at is not None
                else None
            )
            if isinstance(event, AgentThoughtDelta):
                self._reasoning_event_count += 1
                if self._first_reasoning_at is None:
                    self._first_reasoning_at = now
                    self._first_reasoning_seconds = elapsed
                self._last_reasoning_at = now
            elif isinstance(event, AgentMessageDelta):
                self._assistant_event_count += 1
                if self._first_assistant_seconds is None:
                    self._first_assistant_seconds = elapsed
            elif isinstance(event, ToolCallStart):
                self._tool_call_event_count += 1
                self._tool_call_started_count += 1
                if self._first_tool_call_seconds is None:
                    self._first_tool_call_seconds = elapsed
                if event.tool_call_id:
                    self._tool_running_since[event.tool_call_id] = now
            elif isinstance(event, ToolCallUpdate):
                self._tool_update_event_count += 1
                if event.tool_call_id and event.tool_call_id not in self._tool_running_since:
                    self._tool_running_since[event.tool_call_id] = now
            elif isinstance(event, ToolCallComplete):
                self._tool_completed_count += 1
                started = self._tool_running_since.pop(event.tool_call_id, None)
                if started is not None:
                    self._tool_wait_seconds += max(0.0, now - started)
            elif isinstance(event, ToolFailure):
                self._tool_failed_count += 1
                started = self._tool_running_since.pop(event.tool_call_id, None)
                if started is not None:
                    self._tool_wait_seconds += max(0.0, now - started)
            if (
                meaningful
                and self._prompt_started_at is not None
                and self._task_state in {"running", "cancelling"}
            ):
                if self._first_progress_seconds is None:
                    self._first_progress_seconds = elapsed
                    self._first_event_seconds = elapsed
                self._last_progress_at = now
                self._last_progress_type = type(event).__name__
        callback = self.on_event
        if callback is not None:
            try:
                callback(event)
            except Exception:
                # Sink failures must not kill the ACP reader thread.
                pass

    def _force_cancel_prompt(self, request: ACPRequest) -> None:
        with self._lock:
            if self._prompt_request is not request:
                return
            transport = self.transport
        request.cancel()
        if transport is not None:
            transport.close(graceful_timeout=1.0)

    def _record_cancel_latency(self) -> None:
        with self._lock:
            started = getattr(self, "_cancel_requested_at", None)
            self._cancel_requested_at = None
        if started is not None:
            self.timings["cancel_latency"] = time.perf_counter() - started

    @staticmethod
    def _valid_id(value: Any) -> bool:
        return isinstance(value, (int, str)) and not isinstance(value, bool)

    @staticmethod
    def _session_id(result: Any) -> str:
        return str(result.get("sessionId", "")) if isinstance(result, dict) else ""

    @staticmethod
    def _parse_auth_methods(payload: Any) -> tuple[ACPAuthMethod, ...]:
        if not isinstance(payload, list):
            return ()
        methods = []
        for item in payload:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            methods.append(
                ACPAuthMethod(
                    method_id=str(item["id"]),
                    name=str(item.get("name", item["id"])),
                    kind=str(item.get("type", item.get("kind", ""))),
                    description=str(item.get("description", "")),
                )
            )
        return tuple(methods)

    @staticmethod
    def _supports(container: Any, key: str) -> bool:
        return (
            isinstance(container, dict)
            and key in container
            and container[key] is not False
            and container[key] is not None
        )

    @classmethod
    def _auth_status_supported(
        cls, initialize_result: dict[str, Any], agent_capabilities: dict[str, Any]
    ) -> bool:
        if cls._supports(agent_capabilities, "authStatus"):
            return True
        for key in ("authCapabilities", "authenticationCapabilities"):
            auth = initialize_result.get(key, agent_capabilities.get(key))
            if cls._supports(auth, "status"):
                return True
        return False

    @staticmethod
    def _config_option(result: dict[str, Any], option_id: str) -> dict[str, Any] | None:
        options = result.get("configOptions")
        if not isinstance(options, list):
            return None
        return next(
            (
                option
                for option in options
                if isinstance(option, dict) and option.get("id") == option_id
            ),
            None,
        )

    @staticmethod
    def _ensure_option_value(option: dict[str, Any], value: str, label: str) -> None:
        available: set[str] = set()
        options = option.get("options", [])
        if isinstance(options, list):
            for item in options:
                if not isinstance(item, dict):
                    continue
                nested = item.get("options")
                if isinstance(nested, list):
                    available.update(
                        str(child["value"])
                        for child in nested
                        if isinstance(child, dict) and "value" in child
                    )
                elif "value" in item:
                    available.add(str(item["value"]))
        if value not in available:
            raise KiloACPError(f"The selected Kilo {label} is not available in ACP: {value}")

    @staticmethod
    def _available_mode_ids(result: dict[str, Any]) -> set[str]:
        modes = result.get("modes")
        if isinstance(modes, dict):
            available = modes.get("availableModes")
            if isinstance(available, list):
                return {
                    str(item["id"])
                    for item in available
                    if isinstance(item, dict) and item.get("id")
                }
        return set()

    @staticmethod
    def extract_session_options(
        result: dict[str, Any],
    ) -> tuple[list[tuple[str, str]], str, list[tuple[str, str]], str]:
        """Return (modes, current_mode, models, current_model) from session payload."""
        modes: list[tuple[str, str]] = []
        current_mode = ""
        models: list[tuple[str, str]] = []
        current_model = ""

        def _collect_option_choices(option: dict[str, Any], out: list[tuple[str, str]]) -> None:
            seen = {item[0] for item in out}
            for item in option.get("options", []) or []:
                if not isinstance(item, dict):
                    continue
                nested = item.get("options")
                if isinstance(nested, list):
                    for child in nested:
                        if isinstance(child, dict) and "value" in child:
                            val = str(child["value"])
                            if val not in seen:
                                seen.add(val)
                                out.append((val, str(child.get("name") or child.get("label") or val)))
                elif "value" in item:
                    val = str(item["value"])
                    if val not in seen:
                        seen.add(val)
                        out.append((val, str(item.get("name") or item.get("label") or val)))

        mode_opt = KiloACPClient._config_option(result, "mode")
        if mode_opt is not None:
            current_mode = str(mode_opt.get("currentValue", ""))
            _collect_option_choices(mode_opt, modes)
        modes_obj = result.get("modes")
        if isinstance(modes_obj, dict):
            if not current_mode:
                current_mode = str(modes_obj.get("currentModeId", ""))
            seen_m = {m[0] for m in modes}
            for item in modes_obj.get("availableModes", []) or []:
                if isinstance(item, dict) and item.get("id"):
                    mid = str(item["id"])
                    if mid not in seen_m:
                        seen_m.add(mid)
                        modes.append((mid, str(item.get("name") or mid)))

        model_opt = KiloACPClient._config_option(result, "model")
        if model_opt is not None:
            current_model = str(model_opt.get("currentValue", ""))
            _collect_option_choices(model_opt, models)

        return modes, current_mode, models, current_model

    @staticmethod
    def _error_info(exc: Exception) -> ACPErrorInfo:
        if isinstance(exc, ACPRemoteError):
            return ACPErrorInfo(exc.code, exc.message, exc.data)
        return ACPErrorInfo(None, str(exc))


def send_prompt_with_policy(
    client: Any,
    session_id: str,
    prompt: str,
    *,
    timeout: float | None = None,
    policy: PromptTimeoutPolicy | None = None,
) -> Any:
    """Call ``client.send_prompt`` passing ``policy`` when the client supports it."""
    import inspect

    try:
        params = inspect.signature(client.send_prompt).parameters
    except (TypeError, ValueError):
        params = {}
    kwargs: dict[str, Any] = {}
    if "timeout" in params:
        kwargs["timeout"] = timeout
    if policy is not None and "policy" in params:
        kwargs["policy"] = policy
    return client.send_prompt(session_id, prompt, **kwargs)
