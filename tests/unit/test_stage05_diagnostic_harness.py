"""Tests for the read-only agent diagnostic harness."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

from aura.integrations.kilo_acp import (
    ACPPromptResult,
    AgentMessageDelta,
    AgentMessageStart,
    KiloACPPromptTimeout,
    PromptTimeoutPolicy,
)

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "diagnose_agent.py"


def _load_harness():
    spec = importlib.util.spec_from_file_location("diagnose_agent_harness", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeClient:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.on_event = None
        self.on_permission = None
        self.error = error
        self.resolved: list[tuple[Any, Any]] = []
        self.policy = None

    def send_prompt(self, session_id: str, prompt: str, *, policy=None):
        self.policy = policy
        if self.error is not None:
            raise self.error
        assert self.on_event is not None
        self.on_event(AgentMessageStart(session_id))
        self.on_event(AgentMessageDelta(session_id, "OK"))
        return ACPPromptResult(session_id, "end_turn", 0.2, 0.1)

    def resolve_permission(self, request_id, option_id) -> None:
        self.resolved.append((request_id, option_id))


def test_live_prompt_collects_events_timings_and_restores_callbacks() -> None:
    harness = _load_harness()
    client = _FakeClient()
    previous = object()
    client.on_event = previous
    result = harness.run_live_prompt(
        client,
        "ses_1",
        "hello",
        policy=PromptTimeoutPolicy.inline(),
    )
    assert result["status"] == "ok"
    assert result["output_preview"] == "OK"
    assert result["first_response_seconds"] is not None
    assert result["event_count"] == 2
    assert "response_issues" in result
    assert client.on_event is previous
    assert client.on_permission is None


def test_live_prompt_timeout_reports_stage_not_success() -> None:
    harness = _load_harness()
    error = KiloACPPromptTimeout(
        "Kilo prompt timed out (first_event_timeout) after 1.0s",
        stage="first_event_timeout",
        elapsed=1.0,
        policy="diagnostic",
    )
    client = _FakeClient(error=error)
    result = harness.run_live_prompt(
        client,
        "ses_1",
        "hello",
        policy=PromptTimeoutPolicy.inline(),
    )
    assert result["status"] == "timeout"
    assert result["stop_reason"] == "first_event_timeout"
    assert "timed out" in result["error"]


def test_live_prompt_flags_raw_tool_call_text_and_never_executes_it() -> None:
    harness = _load_harness()

    class RawToolClient(_FakeClient):
        def send_prompt(self, session_id: str, prompt: str, *, policy=None):
            self.on_event(AgentMessageDelta(session_id, '{"name": "Create", "arguments": {"todos": []}}'))
            return ACPPromptResult(session_id, "end_turn", 0.1, 0.05)

    client = RawToolClient()
    result = harness.run_live_prompt(
        client, "ses_1", "make a todo", policy=PromptTimeoutPolicy.inline()
    )
    assert result["status"] == "ok"
    assert "malformed_tool_call" in result["response_issues"]
    assert client.resolved == []


def test_policy_arguments_are_bounded_by_total_timeout() -> None:
    harness = _load_harness()
    args = harness.build_parser().parse_args(
        ["--timeout", "20", "--first-event-timeout", "99", "--stall-timeout", "99"]
    )
    policy = harness._policy_from_args(args)
    assert policy.prompt_timeout == 20.0
    assert policy.first_event_timeout == 20.0
    assert policy.stall_timeout == 20.0
    offline = harness.build_parser().parse_args([])
    assert offline.live is False
    assert offline.tool_probe is False
