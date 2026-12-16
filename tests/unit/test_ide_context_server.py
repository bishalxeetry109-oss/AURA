"""Unit tests for the IDE-local MCP context server."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.integrations.ide_context_server import IdeContext, _dispatch


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text(
        "def hello():\n    return 'world'\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    return tmp_path


def _call(ctx: IdeContext, method: str, params: dict | None = None, rid: int = 1):
    response = _dispatch(ctx, {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
    assert response is not None
    return response


def test_initialize_and_tools_list(workspace: Path) -> None:
    ctx = IdeContext(workspace)
    init = _call(ctx, "initialize")
    assert init["result"]["serverInfo"]["name"] == "kali-ide-context"
    tools = _call(ctx, "tools/list")["result"]["tools"]
    names = [t["name"] for t in tools]
    assert len(names) == len(set(names))
    assert "ide_search_code" in names
    # Order must be stable across calls for prompt-prefix caching.
    again = _call(ctx, "tools/list", {}, 9)["result"]["tools"]
    assert [t["name"] for t in again] == names


def test_outline_is_deterministic(workspace: Path) -> None:
    ctx = IdeContext(workspace)
    first = _call(ctx, "tools/call", {"name": "ide_project_outline", "arguments": {}}, 2)
    second = _call(ctx, "tools/call", {"name": "ide_project_outline", "arguments": {}}, 3)
    assert first["result"] == second["result"]
    text = first["result"]["content"][0]["text"]
    assert "Python: 1" in text
    assert "files_scanned: 2" in text


def test_search_finds_lines(workspace: Path) -> None:
    ctx = IdeContext(workspace)
    result = _call(
        ctx, "tools/call", {"name": "ide_search_code", "arguments": {"query": "hello"}}, 4
    )
    payload = result["result"]
    assert payload["isError"] is False
    assert "src/app.py:1" in payload["content"][0]["text"]


def test_search_requires_query(workspace: Path) -> None:
    ctx = IdeContext(workspace)
    result = _call(
        ctx, "tools/call", {"name": "ide_search_code", "arguments": {}}, 5
    )
    assert "query" in result["result"]["content"][0]["text"]


def test_unknown_tool_and_method(workspace: Path) -> None:
    ctx = IdeContext(workspace)
    bad_tool = _call(ctx, "tools/call", {"name": "nope", "arguments": {}}, 6)
    assert "error" in bad_tool
    bad_method = _call(ctx, "bogus/method", {}, 7)
    assert bad_method["error"]["code"] == -32601


def test_notification_gets_no_response(workspace: Path) -> None:
    ctx = IdeContext(workspace)
    response = _dispatch(
        ctx, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
    )
    assert response is None


def test_tools_call_error_is_structured(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = IdeContext(workspace)

    def boom(_self) -> str:
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(IdeContext, "git_status", boom)
    result = _call(ctx, "tools/call", {"name": "ide_git_status", "arguments": {}}, 8)
    payload = result["result"]
    assert payload["isError"] is True
    assert "disk on fire" in payload["content"][0]["text"]


def test_acp_spec_conversion() -> None:
    from aura.integrations.mcp_client import MCPServerConfig

    spec = MCPServerConfig(
        name="My Server!", command="node", args=["server.js"], env={"A": "1"}
    ).to_acp_spec()
    assert spec["name"] == "My_Server"
    assert spec["env"] == [{"name": "A", "value": "1"}]
    assert spec["args"] == ["server.js"]
    # Non-absolute commands are resolved to an absolute path when possible.
    assert Path(spec["command"]).is_absolute()


def test_json_round_trip() -> None:
    payload = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {}}
    assert json.loads(json.dumps(payload))["method"] == "ping"
