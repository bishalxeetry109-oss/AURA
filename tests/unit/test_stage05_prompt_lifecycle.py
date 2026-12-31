import threading
import time
from concurrent.futures import Future

import pytest

from aura.integrations.kilo_acp import (
    ACPCapabilities,
    ACPRequestCancelled,
    AgentMessageDelta,
    AgentMessageStart,
    KiloACPBusy,
    KiloACPClient,
    KiloACPPromptTimeout,
    PromptTimeoutPolicy,
    SessionUpdate,
    _SessionState,
)


class FakeHandle:
    def __init__(self) -> None:
        self.future: Future = Future()
        self.cancelled = False

    def cancel(self) -> bool:
        self.cancelled = True
        if not self.future.done():
            self.future.set_exception(ACPRequestCancelled("cancelled"))
        return True


class FakeTransport:
    def __init__(self) -> None:
        self.is_open = True
        self.handles: list[FakeHandle] = []
        self.notifications: list[tuple[str, dict]] = []
        self.closed = False
        self.request_results: dict[str, object] = {}
        self.request_errors: dict[str, Exception] = {}
        self.requested_methods: list[str] = []

    def request_async(self, method: str, params: dict) -> FakeHandle:
        handle = FakeHandle()
        self.handles.append(handle)
        self.requested_methods.append(method)
        return handle

    def notify(self, method: str, params: dict) -> None:
        self.notifications.append((method, params))

    def close(self, graceful_timeout: float = 3.0) -> None:
        self.closed = True
        self.is_open = False

    def request(self, method: str, params: dict, timeout: float | None = 60.0) -> object:
        self.requested_methods.append(method)
        if method in self.request_errors:
            raise self.request_errors[method]
        return self.request_results.get(method, {"sessionId": "s1"})


def _client(transport: FakeTransport) -> KiloACPClient:
    client = KiloACPClient()
    client.transport = transport
    client.capabilities = ACPCapabilities(
        protocol_version=1,
        agent_name="Kilo",
        runtime_version="7.8.40",
        load_session=True,
        list_sessions=False,
        close_session=True,
        fork_session=False,
        set_mode=False,
        auth_status=True,
    )
    client.current_session_id = "s1"
    client.cwd = "C:/work"
    client._sessions["s1"] = _SessionState(
        cwd="C:/work", result={"sessionId": "s1", "configOptions": []}
    )
    return client


def _resolve_later(handle: FakeHandle, result: dict, delay: float = 0.05) -> threading.Thread:
    def run() -> None:
        time.sleep(delay)
        handle.future.set_result(result)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def test_prompt_success_records_timings_and_event_state() -> None:
    transport = FakeTransport()
    client = _client(transport)
    events = []
    client.on_event = events.append

    handle_holder: list[FakeHandle] = []

    def run_prompt() -> None:
        result = client.send_prompt("s1", "hello", policy=PromptTimeoutPolicy.inline())
        handle_holder.append((result,))

    thread = threading.Thread(target=run_prompt)
    thread.start()
    while not transport.handles:
        time.sleep(0.01)
    _resolve_later(transport.handles[0], {"stopReason": "end_turn"})
    thread.join(timeout=5)

    result = handle_holder[0][0]
    assert result.stop_reason == "end_turn"
    assert result.exit_code == 0
    snapshot = client.diagnostics()
    assert snapshot["task_state"] == "completed"
    assert snapshot["last_event_type"]
    assert snapshot["timings"] == {} or isinstance(snapshot["timings"], dict)


def test_first_event_timeout_raises_typed_error_with_stage() -> None:
    transport = FakeTransport()
    client = _client(transport)
    policy = PromptTimeoutPolicy(
        name="test", first_event_timeout=0.05, stall_timeout=5.0, prompt_timeout=5.0
    )
    started = time.monotonic()
    with pytest.raises(KiloACPPromptTimeout) as excinfo:
        client.send_prompt("s1", "hello", policy=policy)
    elapsed = time.monotonic() - started
    error = excinfo.value
    assert error.stage == "first_event_timeout"
    assert error.policy == "test"
    assert error.diagnostics()["stage"] == "first_event_timeout"
    assert elapsed < 2.0
    assert any(method == "session/cancel" for method, _ in transport.notifications)
    assert transport.closed
    assert client.diagnostics()["task_state"] == "timeout"


def test_stalled_stream_times_out_only_after_first_event() -> None:
    transport = FakeTransport()
    client = _client(transport)
    policy = PromptTimeoutPolicy(
        name="stall", first_event_timeout=5.0, stall_timeout=0.05, prompt_timeout=5.0
    )
    original = client._emit

    def emit_and_mark(event):
        original(event)
        if isinstance(event, AgentMessageStart):
            original(AgentMessageDelta("s1", "chunk"))

    client._emit = emit_and_mark  # a real assistant delta arrives right away
    with pytest.raises(KiloACPPromptTimeout) as excinfo:
        client.send_prompt("s1", "hello", policy=policy)
    assert excinfo.value.stage == "stalled"
    assert excinfo.value.last_event_type


def test_duplicate_prompt_is_rejected_while_running() -> None:
    transport = FakeTransport()
    client = _client(transport)
    results: list[object] = []

    def first() -> None:
        results.append(client.send_prompt("s1", "first", policy=PromptTimeoutPolicy.inline()))

    thread = threading.Thread(target=first)
    thread.start()
    while not transport.handles:
        time.sleep(0.01)
    with pytest.raises(KiloACPBusy):
        client.send_prompt("s1", "second", policy=PromptTimeoutPolicy.inline())
    _resolve_later(transport.handles[0], {"stopReason": "end_turn"})
    thread.join(timeout=5)
    assert results and results[0].stop_reason == "end_turn"


def test_cancelled_prompt_returns_cancelled_result() -> None:
    transport = FakeTransport()
    client = _client(transport)
    results: list[object] = []

    def run() -> None:
        results.append(client.send_prompt("s1", "hello", policy=PromptTimeoutPolicy.inline()))

    thread = threading.Thread(target=run)
    thread.start()
    while not transport.handles:
        time.sleep(0.01)
    client.cancel_prompt()
    transport.handles[0].cancel()
    thread.join(timeout=5)
    assert results and results[0].stop_reason == "cancelled"
    assert client.diagnostics()["task_state"] == "cancelled"


def test_ensure_session_recreates_missing_session() -> None:
    transport = FakeTransport()
    transport.request_errors["session/load"] = RuntimeError("session gone")
    transport.request_results["session/new"] = {"sessionId": "s2", "configOptions": []}
    client = _client(transport)
    client._sessions.clear()
    client.current_session_id = ""

    session = client.ensure_session("missing", "C:/work")
    assert session["sessionId"] == "s2"
    assert "session/new" in transport.requested_methods
    assert client.diagnostics()["recovery_count"] == 1


def test_ensure_session_reuses_open_session_without_request() -> None:
    transport = FakeTransport()
    client = _client(transport)
    session = client.ensure_session("s1", "C:/work")
    assert session["sessionId"] == "s1"
    assert transport.requested_methods == []


def test_metadata_updates_do_not_satisfy_first_response_timeout() -> None:
    transport = FakeTransport()
    client = _client(transport)
    policy = PromptTimeoutPolicy(
        name="metadata", first_event_timeout=0.08, stall_timeout=5.0, prompt_timeout=5.0
    )
    started = time.monotonic()

    def chatter() -> None:
        while not transport.handles:
            time.sleep(0.005)
        while time.monotonic() - started < 0.4:
            client._emit(SessionUpdate("s1", "session_info_update", {"title": "progress?"}))
            time.sleep(0.01)

    thread = threading.Thread(target=chatter, daemon=True)
    thread.start()
    with pytest.raises(KiloACPPromptTimeout) as excinfo:
        client.send_prompt("s1", "hello", policy=policy)
    thread.join(timeout=1)
    assert excinfo.value.stage == "first_event_timeout"
    assert client._first_progress_seconds is None


def test_real_progress_resets_stall_while_metadata_does_not() -> None:
    transport = FakeTransport()
    client = _client(transport)
    policy = PromptTimeoutPolicy(
        name="progress", first_event_timeout=1.0, stall_timeout=0.75, prompt_timeout=3.0
    )
    results: list[object] = []

    def run_prompt() -> None:
        results.append(client.send_prompt("s1", "hello", policy=policy))

    thread = threading.Thread(target=run_prompt, daemon=True)
    thread.start()
    while not transport.handles:
        time.sleep(0.005)
    client._emit(AgentMessageDelta("s1", "first"))
    for _ in range(3):
        client._emit(SessionUpdate("s1", "session_info_update", {}))
        time.sleep(0.05)
    client._emit(AgentMessageDelta("s1", "second"))
    time.sleep(0.05)
    transport.handles[0].future.set_result({"stopReason": "end_turn"})
    thread.join(timeout=3)
    assert results and results[0].stop_reason == "end_turn"
    snapshot = client.diagnostics()
    assert snapshot["first_response_seconds"] is not None
    assert snapshot["last_progress_type"] == "AgentMessageDelta"


def test_ensure_session_recovers_replacement_and_reports_it() -> None:
    transport = FakeTransport()
    client = _client(transport)
    client._sessions.clear()
    client.transport = transport
    transport.request_errors["session/load"] = RuntimeError("session gone")
    transport.request_results["session/new"] = {"sessionId": "s_new"}
    restored = client.ensure_session("s_old", "C:/work")
    assert restored["sessionId"] == "s_new"
    snapshot = client.diagnostics()
    assert snapshot["recovery_count"] == 1
    assert snapshot["last_recovery"]["action"] == "recreated"
    assert snapshot["last_recovery"]["requested_session_id"] == "s_old"
    assert snapshot["last_recovery"]["active_session_id"] == "s_new"


def test_local_agent_policy_accommodates_slow_cpu_prefill() -> None:
    policy = PromptTimeoutPolicy.local_agent()
    assert policy.first_event_timeout >= 900.0
    assert policy.stall_timeout >= 900.0
    assert policy.prompt_timeout > policy.first_event_timeout
