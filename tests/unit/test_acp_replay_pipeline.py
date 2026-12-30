"""Deterministic ACP replay: transcript -> client events -> proposal -> change set."""
from __future__ import annotations

import io
import json
import queue
from pathlib import Path
from typing import Any

from aura.ai.agent_response import inspect_assistant_response
from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.kilo_change_proposals import create_change_set_from_response
from aura.integrations import kilo_acp
from aura.integrations.kilo_acp import (
    AgentMessageDelta,
    AgentThoughtDelta,
    KiloACPClient,
    ToolCallComplete,
    ToolCallStart,
    UsageUpdate,
)
from aura.services.agent_coordinator import AgentCoordinator

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "replay_proposal_turn.json"


class _QueueReader:
    def __init__(self) -> None:
        self.lines: queue.Queue[str | None] = queue.Queue()

    def readline(self) -> str:
        line = self.lines.get()
        return "" if line is None else line

    def put(self, line: str | None) -> None:
        self.lines.put(line)


class _Stdin:
    def __init__(self, process: _ScriptedProcess) -> None:
        self.process = process
        self.messages: list[dict[str, Any]] = []
        self.closed = False

    def write(self, payload: str) -> int:
        message = json.loads(payload)
        self.messages.append(message)
        self.process.handle(message)
        return len(payload)

    def flush(self) -> None:
        return

    def close(self) -> None:
        self.closed = True
        self.process.stdout.put(None)


class _ScriptedProcess:
    """Minimal ACP peer that replays the recorded fixture for one prompt turn."""

    def __init__(self, script: dict[str, Any]) -> None:
        self.script = script
        self.stdout = _QueueReader()
        self.stderr = io.StringIO()
        self.stdin = _Stdin(self)
        self.returncode: int | None = None
        self.pid = 9001

    def handle(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        request_id = message.get("id")
        if method == "initialize":
            self.respond(
                request_id,
                {
                    "protocolVersion": 1,
                    "agentInfo": {"name": "Kilo", "version": "7.8.40"},
                    "agentCapabilities": {
                        "loadSession": True,
                        "sessionCapabilities": {"setMode": {}},
                    },
                    "authMethods": [],
                },
            )
        elif method == "session/new":
            self.respond(
                request_id,
                {
                    "sessionId": self.script["session_id"],
                    "configOptions": [],
                },
            )
        elif method == "session/prompt":
            self.replay()
            self.respond(request_id, {"stopReason": "end_turn"})
        elif method == "session/cancel":
            return

    def replay(self) -> None:
        session_id = self.script["session_id"]
        tool_call = self.script["tool_call"]
        self.update(
            session_id,
            "agent_thought_chunk",
            content={"type": "text", "text": self.script["thought"]},
        )
        self.update(
            session_id,
            "tool_call",
            toolCallId=tool_call["id"],
            title=tool_call["title"],
            rawInput=tool_call["input"],
            status="in_progress",
        )
        self.update(
            session_id,
            "tool_call_update",
            toolCallId=tool_call["id"],
            title=tool_call["title"],
            rawOutput={"text": tool_call["output"]},
            status="completed",
        )
        self.update(
            session_id,
            "usage_update",
            used=self.script["usage"]["used"],
            size=self.script["usage"]["size"],
        )
        text = json.dumps(self.script["proposal"], ensure_ascii=False)
        self.update(session_id, "agent_message_chunk", content={"type": "text", "text": text})

    def update(self, session_id: str, kind: str, **fields: Any) -> None:
        payload = {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {"sessionUpdate": kind, **fields},
            },
        }
        self.stdout.put(json.dumps(payload) + "\n")

    def respond(self, request_id, result=None, error=None) -> None:
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
        message["error" if error is not None else "result"] = (
            error if error is not None else result
        )
        self.stdout.put(json.dumps(message) + "\n")

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        self.returncode = 0
        return 0

    def kill(self) -> None:
        self.returncode = -9
        self.stdout.put(None)


def _run_replay(monkeypatch, script: dict[str, Any]):
    process = _ScriptedProcess(script)
    monkeypatch.setattr(kilo_acp, "launch_acp_process", lambda *_a, **_kw: process)
    events: list[Any] = []
    client = KiloACPClient(on_event=events.append)
    client.connect(".")
    client.initialize()
    client.create_session(".")
    result = client.send_prompt(script["session_id"], "raise x to 10")
    return client, result, events


def test_replay_turn_maps_events_response_and_change_set(monkeypatch, tmp_path: Path) -> None:
    script = json.loads(FIXTURE.read_text(encoding="utf-8"))
    root = tmp_path / "ws"
    root.mkdir()
    (root / "app.py").write_bytes(b"x = 1\n")

    client, result, events = _run_replay(monkeypatch, script)
    try:
        assert result.stop_reason == "end_turn"
        assert any(
            isinstance(event, AgentThoughtDelta) and event.text == script["thought"]
            for event in events
        )
        assert any(isinstance(event, ToolCallStart) for event in events)
        assert any(isinstance(event, ToolCallComplete) for event in events)
        assert any(
            isinstance(event, UsageUpdate) and event.used == script["usage"]["used"]
            for event in events
        )
        response_text = "".join(
            event.text for event in events if isinstance(event, AgentMessageDelta)
        )
        assert json.loads(response_text)["type"] == "kali_change_proposal"

        issues = inspect_assistant_response(response_text)
        assert issues == []

        proposal_service = ChangeProposalService(
            coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
        )
        change_set_service = ChangeSetService(proposal_service)
        change_set = create_change_set_from_response(
            response_text, change_set_service, root, task_id="task-replay"
        )
        assert change_set is not None
        assert [item.file_path for item in change_set.files] == ["app.py"]
        entry = change_set.files[0]
        assert entry.proposed_content == "x = 10\n"
        assert "+x = 10" in entry.patch
        # Nothing is applied until the user approves.
        assert (root / "app.py").read_bytes() == b"x = 1\n"
    finally:
        client.shutdown()
