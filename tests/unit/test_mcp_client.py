"""MCP client tests: config persistence, protocol handshake against a real
subprocess mock server, tool namespacing, and runtime wiring."""
from __future__ import annotations

import sys
from pathlib import Path

from aura.integrations.mcp_client import MCPManager, MCPServerConfig

MOCK_SERVER = Path(__file__).parent.parent / "mock_mcp_server.py"


def _manager(tmp_path: Path, **overrides) -> MCPManager:
    cfg = MCPServerConfig(
        name="mock srv",
        command=sys.executable,
        args=[str(MOCK_SERVER)],
        **overrides,
    )
    manager = MCPManager(config_path=tmp_path / "mcp_servers.json")
    manager.add_server(cfg)
    return manager


def test_config_roundtrip(tmp_path: Path) -> None:
    manager = _manager(tmp_path, trusted=True)
    again = MCPManager(config_path=manager.config_path)
    cfgs = again.servers()
    assert len(cfgs) == 1
    assert cfgs[0].name == "mock srv"
    assert cfgs[0].trusted is True
    assert again.remove_server("mock srv") is True
    assert MCPManager(config_path=manager.config_path).servers() == []


def test_connect_discover_and_call(tmp_path: Path) -> None:
    manager = _manager(tmp_path)
    status = manager.connect_all()
    assert "connected" in status["mock srv"], status

    tools = manager.tools()
    assert [t.name for t in tools] == ["echo"]
    tool = tools[0]
    # Namespaced, sanitized qualified name.
    assert tool.qualified_name == "mcp_mock_srv_echo"
    schema = tool.schema()
    assert schema["function"]["name"] == "mcp_mock_srv_echo"

    result = manager.call_tool("mcp_mock_srv_echo", {"text": "hello"})
    assert result["isError"] is False
    assert result["content"][0]["text"] == "echo:hello"

    manager.close()


def test_trusted_tool_detection(tmp_path: Path) -> None:
    trusted = _manager(tmp_path / "a", trusted=True)
    untrusted = _manager(tmp_path / "b", trusted=False)
    trusted.connect_all()
    untrusted.connect_all()
    assert trusted.is_trusted("mcp_mock_srv_echo") is True
    assert untrusted.is_trusted("mcp_mock_srv_echo") is False
    trusted.close()
    untrusted.close()


def test_schemas_valid_for_model_request(tmp_path: Path) -> None:
    manager = _manager(tmp_path)
    manager.connect_all()
    for schema in manager.schemas():
        fn = schema["function"]
        assert fn["name"].startswith("mcp_")
        assert set(schema) == {"type", "function"}
        assert fn["parameters"]["type"] == "object"
    manager.close()


def test_disabled_server_not_connected(tmp_path: Path) -> None:
    manager = _manager(tmp_path)
    manager.set_enabled("mock srv", False)
    assert manager.status()["mock srv"] == "disabled"
    assert manager.connect_all() == {}
    assert manager.tools() == []
