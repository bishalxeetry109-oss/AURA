"""Tests for local automation engine."""
from __future__ import annotations

import sys
from pathlib import Path

from aura.automation.engine import AutomationEngine
from aura.automation.models import ActionConfig, ActionType, TriggerConfig, TriggerType, Workflow
import aura.integrations.kilo_acp as acp_mod
from aura.integrations.kilo_acp import ACPPromptResult, AgentMessageDelta
import aura.integrations.kilo_config as kc_mod


class _Events:
    def __init__(self):
        self.messages = []

    def emit(self, message, channel):
        self.messages.append((channel, message))


class _Output:
    def emit(self, message, channel):
        pass


class _State:
    def __init__(self, root: Path):
        self.workspace = type("W", (), {"root": root})()
        self.events = type("E", (), {"output_message": _Output()})()
        self.agent_runtime = type("R", (), {"checkpoint_manager": None})()

    def refresh_project_memory(self):
        return 3


def test_automation_persists_and_runs_command(tmp_path: Path) -> None:
    state = _State(tmp_path)
    engine = AutomationEngine(
        state=state,
        workflows_path=tmp_path / "workflows.json",
        history_path=tmp_path / "runs.json",
    )
    wf = Workflow(
        name="Echo",
        project_root=str(tmp_path),
        trigger=TriggerConfig(type=TriggerType.MANUAL),
        actions=[ActionConfig(type=ActionType.RUN_COMMAND, command=f"{sys.executable} -c \"print('hello')\"")],
    )
    engine.upsert_workflow(wf)
    loaded = engine.list_workflows()
    assert any(w.name == "Echo" for w in loaded)

    run = engine.run_workflow(wf)
    assert run.status.value == "completed"
    assert run.steps[0].status.value == "completed"
    assert "hello" in run.steps[0].output.lower()

    runs = engine.list_runs()
    assert runs and runs[0].workflow_name == "Echo"


def test_automation_due_interval(tmp_path: Path) -> None:
    state = _State(tmp_path)
    engine = AutomationEngine(
        state=state,
        workflows_path=tmp_path / "workflows.json",
        history_path=tmp_path / "runs.json",
        now=lambda: 1000.0,
    )
    wf = Workflow(
        name="Scheduled",
        enabled=True,
        trigger=TriggerConfig(type=TriggerType.INTERVAL, interval_seconds=60),
        actions=[ActionConfig(type=ActionType.NOTIFY, message="hi")],
        last_run_at=900.0,
    )
    engine.save_workflows([wf])
    due = engine.due_workflows(moment=961.0)
    assert len(due) == 1
    assert due[0].name == "Scheduled"


def test_automation_refuses_denied_command(tmp_path: Path) -> None:
    state = _State(tmp_path)
    engine = AutomationEngine(
        state=state,
        workflows_path=tmp_path / "workflows.json",
        history_path=tmp_path / "runs.json",
    )
    wf = Workflow(
        name="Danger",
        project_root=str(tmp_path),
        trigger=TriggerConfig(type=TriggerType.MANUAL),
        actions=[ActionConfig(type=ActionType.RUN_COMMAND, command="rm -rf /")],
    )
    run = engine.run_workflow(wf)

    assert run.status.value == "failed"
    assert "blocked by policy" in (run.steps[0].error or "").lower()


def test_automation_command_runs_without_a_shell(tmp_path: Path) -> None:
    state = _State(tmp_path)
    engine = AutomationEngine(
        state=state,
        workflows_path=tmp_path / "workflows.json",
        history_path=tmp_path / "runs.json",
    )
    wf = Workflow(
        name="Echo",
        project_root=str(tmp_path),
        trigger=TriggerConfig(type=TriggerType.MANUAL),
        actions=[
            ActionConfig(type=ActionType.RUN_COMMAND, command=f"{sys.executable} -c \"print('hello')\"")
        ],
    )
    run = engine.run_workflow(wf)

    assert run.status.value == "completed"
    assert "hello" in run.steps[0].output.lower()


class _NoopChange:
    changed = False


class _FakeKiloClient:
    """Stand-in Kilo ACP client used by automation tests (no real kilo/ollama needed)."""

    def __init__(self, *args, on_event=None, **kwargs):
        self.calls: list[tuple] = []
        self.on_event = on_event

    def connect(self, cwd: str) -> None:
        self.calls.append(("connect", cwd))

    def initialize(self) -> None:
        self.calls.append(("initialize",))

    def create_session(self, cwd: str, *, mcp_servers=None) -> dict:
        self.calls.append(("create_session", mcp_servers))
        return {"sessionId": "agent-s1"}

    def set_model(self, session_id: str, model_id: str) -> None:
        self.calls.append(("set_model", model_id))

    def send_prompt(self, session_id: str, prompt: str, *, timeout: float) -> ACPPromptResult:
        self.calls.append(("send_prompt", prompt))
        if self.on_event is not None:
            self.on_event(AgentMessageDelta(session_id, prompt))
        return ACPPromptResult(
            session_id=session_id,
            stop_reason="end_turn",
            elapsed_seconds=0.1,
            first_event_seconds=0.05,
        )

    def shutdown(self) -> None:
        self.calls.append(("shutdown",))


def test_run_agent_task_runs_real_agent_not_disabled_stub(
    tmp_path: Path, monkeypatch
) -> None:
    seen: list[str] = []

    class _Client(_FakeKiloClient):
        def send_prompt(self, session_id: str, prompt: str, *, timeout: float) -> ACPPromptResult:
            seen.append(prompt)
            return super().send_prompt(session_id, prompt, timeout=timeout)

    monkeypatch.setattr(acp_mod, "KiloACPClient", _Client)
    monkeypatch.setattr(
        kc_mod.KiloConfigManager, "ensure_local_ollama", lambda self, **kw: _NoopChange()
    )

    state = _State(tmp_path)
    engine = AutomationEngine(state=state)
    wf = Workflow(
        name="Agent Task",
        project_root=str(tmp_path),
        trigger=TriggerConfig(type=TriggerType.MANUAL),
        actions=[ActionConfig(type=ActionType.RUN_AGENT_TASK, prompt="write a function", timeout_seconds=120)],
    )
    engine.upsert_workflow(wf)
    run = engine.run_workflow(wf)
    assert run.status.value == "completed"
    assert run.steps[0].status.value == "completed"
    # It actually ran the agent instead of returning the disabled stub message.
    assert "disabled" not in run.steps[0].output
    assert run.steps[0].output == "write a function"
    assert seen and seen[0] == "write a function"


def test_run_agent_task_propagates_real_error(tmp_path: Path, monkeypatch) -> None:
    class _BadClient(_FakeKiloClient):
        def send_prompt(self, session_id: str, prompt: str, *, timeout: float) -> ACPPromptResult:
            raise RuntimeError("connection refused")

    monkeypatch.setattr(acp_mod, "KiloACPClient", _BadClient)
    monkeypatch.setattr(
        kc_mod.KiloConfigManager, "ensure_local_ollama", lambda self, **kw: _NoopChange()
    )

    state = _State(tmp_path)
    engine = AutomationEngine(state=state)
    wf = Workflow(
        name="Agent Fail",
        project_root=str(tmp_path),
        trigger=TriggerConfig(type=TriggerType.MANUAL),
        actions=[ActionConfig(type=ActionType.RUN_AGENT_TASK, prompt="boom", timeout_seconds=120)],
    )
    engine.upsert_workflow(wf)
    run = engine.run_workflow(wf)
    assert run.status.value == "failed"
    assert run.steps[0].status.value == "failed"
    # A real error surfaces; never the fake "disabled" success message.
    assert "disabled" not in (run.steps[0].error or "")
    assert "Agent task failed" in (run.steps[0].error or "")
