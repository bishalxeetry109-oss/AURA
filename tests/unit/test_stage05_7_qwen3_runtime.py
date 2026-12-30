"""Stage 05.7 Qwen3 thinking controls, reasoning progress, and ACP evidence."""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import Future
from pathlib import Path

import pytest

from aura.ai.agent_response import inspect_assistant_response
from aura.ai.thinking_control import (
    UnsupportedThinkingOption,
    normalize_thinking_option,
    supports_thinking,
)
from aura.integrations.kilo_acp import (
    ACPCapabilities,
    ACPRequestCancelled,
    AgentMessageDelta,
    AgentThoughtDelta,
    KiloACPClient,
    KiloACPPromptTimeout,
    PromptTimeoutPolicy,
    ToolCallComplete,
    ToolCallStart,
    ToolCallUpdate,
    _SessionState,
)
from aura.integrations.kilo_config import KiloConfigManager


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

    def request_async(self, method: str, params: dict) -> FakeHandle:
        handle = FakeHandle()
        self.handles.append(handle)
        return handle

    def notify(self, method: str, params: dict) -> None:
        self.notifications.append((method, params))

    def close(self, graceful_timeout: float = 3.0) -> None:
        self.closed = True
        self.is_open = False


def _client() -> tuple[KiloACPClient, FakeTransport]:
    transport = FakeTransport()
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
    return client, transport


def _wait_for_handle(transport: FakeTransport) -> FakeHandle:
    deadline = time.monotonic() + 2.0
    while not transport.handles and time.monotonic() < deadline:
        time.sleep(0.005)
    assert transport.handles
    return transport.handles[-1]


def test_supported_thinking_detection_and_values() -> None:
    show = {"capabilities": ["completion", "tools", "thinking"]}
    assert supports_thinking(show) is True
    assert supports_thinking({"capabilities": ["completion", "tools"]}) is False
    assert normalize_thinking_option("max") == "max"


def test_unsupported_thinking_option_is_rejected() -> None:
    with pytest.raises(UnsupportedThinkingOption):
        normalize_thinking_option("disabled")


def test_provider_think_option_writes_to_project_kilo_config(tmp_path: Path) -> None:
    path = tmp_path / ".kilocode" / "kilo.json"
    manager = KiloConfigManager(path)
    manager.ensure_local_ollama(
        model="qwen3:4b",
        base_url="http://127.0.0.1:11434/v1",
        context=16384,
        output=8192,
        tool_call=True,
        thinking=False,
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    model = data["provider"]["ollama"]["models"]["qwen3:4b"]
    assert model["options"]["think"] is False
    assert data["model"] == "ollama/qwen3:4b"

    with pytest.raises(UnsupportedThinkingOption):
        manager.ensure_local_ollama(model="qwen3:4b", thinking="unsupported")


def test_reasoning_deltas_do_not_count_as_meaningful_progress() -> None:
    client, transport = _client()
    policy = PromptTimeoutPolicy(
        name="reasoning", first_event_timeout=2.0, stall_timeout=2.0, prompt_timeout=4.0
    )
    result: list[object] = []

    thread = threading.Thread(
        target=lambda: result.append(
            client.send_prompt("s1", "hello", policy=policy)
        ),
        daemon=True,
    )
    thread.start()
    handle = _wait_for_handle(transport)
    client._emit(AgentThoughtDelta("s1", "thinking..."))
    client._emit(AgentThoughtDelta("s1", "...still thinking"))
    assert client.diagnostics()["first_response_seconds"] is None
    assert client.diagnostics()["first_meaningful_progress_seconds"] is None
    client._emit(AgentMessageDelta("s1", "answer"))
    handle.future.set_result({"stopReason": "end_turn"})
    thread.join(timeout=3)
    snapshot = client.diagnostics()
    assert result
    assert snapshot["reasoning_event_count"] == 2
    assert snapshot["assistant_message_event_count"] == 1
    assert snapshot["first_reasoning_seconds"] is not None
    assert snapshot["first_meaningful_progress_seconds"] is not None
    assert snapshot["last_progress_type"] == "AgentMessageDelta"


def test_reasoning_only_timeout_reports_no_meaningful_progress() -> None:
    client, transport = _client()
    policy = PromptTimeoutPolicy(
        name="reasoning-timeout",
        first_event_timeout=0.1,
        stall_timeout=2.0,
        prompt_timeout=2.0,
    )
    stop = threading.Event()

    def chatter() -> None:
        while not transport.handles:
            time.sleep(0.002)
        while not stop.is_set():
            client._emit(AgentThoughtDelta("s1", "thinking"))
            time.sleep(0.02)

    thread = threading.Thread(target=chatter, daemon=True)
    thread.start()
    started = time.monotonic()
    with pytest.raises(KiloACPPromptTimeout) as excinfo:
        client.send_prompt("s1", "hello", policy=policy)
    elapsed = time.monotonic() - started
    stop.set()
    thread.join(timeout=1)
    snapshot = client.diagnostics()
    assert excinfo.value.stage == "first_event_timeout"
    assert elapsed < 2.0
    assert snapshot["first_response_seconds"] is None
    assert snapshot["first_meaningful_progress_seconds"] is None
    assert snapshot["reasoning_event_count"] > 0
    assert snapshot["timeout_reason"] == "first_event_timeout"
    assert "reasoning_events=" in str(excinfo.value)
    assert "session/cancel" in [method for method, _ in transport.notifications]


def test_genuine_tool_call_lifecycle_counts_and_timing() -> None:
    client, transport = _client()
    policy = PromptTimeoutPolicy(
        name="tools", first_event_timeout=2.0, stall_timeout=2.0, prompt_timeout=4.0
    )
    result: list[object] = []

    thread = threading.Thread(
        target=lambda: result.append(
            client.send_prompt("s1", "read README", policy=policy)
        ),
        daemon=True,
    )
    thread.start()
    handle = _wait_for_handle(transport)
    client._emit(AgentThoughtDelta("s1", "need read"))
    client._emit(
        ToolCallStart("s1", "call-1", "read", {"path": "README.md"})
    )
    client._emit(
        ToolCallUpdate("s1", "call-1", "read", "in_progress", {"path": "README.md"})
    )
    time.sleep(0.02)
    client._emit(
        ToolCallComplete("s1", "call-1", "read", {"content": "# Safe"})
    )
    handle.future.set_result({"stopReason": "end_turn"})
    thread.join(timeout=3)
    snapshot = client.diagnostics()
    assert result
    assert snapshot["tool_call_events"] == 1
    assert snapshot["tool_call_started_count"] == 1
    assert snapshot["tool_update_event_count"] == 1
    assert snapshot["tool_completed_count"] == 1
    assert snapshot["tool_lifecycle_event_count"] == 3
    assert snapshot["first_tool_call_seconds"] is not None
    assert snapshot["tool_wait_seconds"] >= 0.02
    assert snapshot["last_progress_type"] == "ToolCallComplete"


def test_assistant_text_json_is_never_a_tool_event() -> None:
    client, _transport = _client()
    raw_json = '{"name": "read", "arguments": {"path": "README.md"}}'
    issues = inspect_assistant_response(raw_json)
    assert issues and issues[0].kind == "malformed_tool_call"
    events = client._map_update(
        "s1",
        {
            "sessionUpdate": "agent_message_chunk",
            "content": {"type": "text", "text": raw_json},
        },
        False,
    )
    assert [type(event) for event in events] == [AgentMessageDelta]
    assert client.diagnostics()["tool_call_events"] == 0


def test_cancellation_remains_graceful_after_reasoning() -> None:
    client, transport = _client()
    result: list[object] = []

    thread = threading.Thread(
        target=lambda: result.append(
            client.send_prompt("s1", "hello", policy=PromptTimeoutPolicy.agent())
        ),
        daemon=True,
    )
    thread.start()
    handle = _wait_for_handle(transport)
    client._emit(AgentThoughtDelta("s1", "thinking"))
    client.cancel_prompt()
    handle.cancel()
    thread.join(timeout=3)
    assert result and result[0].stop_reason == "cancelled"
    assert client.diagnostics()["task_state"] == "cancelled"


