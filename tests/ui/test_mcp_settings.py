"""UI tests for the MCP Servers settings page."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.integrations.mcp_client import MCPManager
from aura.ui.widgets.settings_workspace import SettingsWorkspace

MOCK_SERVER = Path(__file__).parent.parent / "mock_mcp_server.py"


def _workspace(tmp_path: Path) -> tuple[SettingsWorkspace, MCPManager]:
    manager = MCPManager(config_path=tmp_path / "mcp_servers.json")
    ws = SettingsWorkspace(AppConfig(), mcp_manager=manager)
    return ws, manager


def test_mcp_page_hidden_without_manager(qapp, tmp_path) -> None:
    ws = SettingsWorkspace(AppConfig())
    names = [ws.navigation.item(i).text() for i in range(ws.navigation.count())]
    assert "MCP Servers" not in names
    ws.deleteLater()


def test_mcp_page_present_with_manager(qapp, tmp_path) -> None:
    ws, _ = _workspace(tmp_path)
    names = [ws.navigation.item(i).text() for i in range(ws.navigation.count())]
    assert "MCP Servers" in names
    ws.deleteLater()


def test_add_update_and_remove_server(qapp, tmp_path) -> None:
    ws, manager = _workspace(tmp_path)
    ws.mcp_name.setText("my srv")
    ws.mcp_command.setText(sys.executable)
    ws.mcp_args.setText(str(MOCK_SERVER))
    ws.mcp_env.setText("FOO=bar, BAZ=qux")
    ws.mcp_trusted.setChecked(True)
    ws._mcp_add_or_update()
    cfgs = manager.servers()
    assert len(cfgs) == 1
    assert cfgs[0].name == "my srv"
    assert cfgs[0].args == [str(MOCK_SERVER)]
    assert cfgs[0].env == {"FOO": "bar", "BAZ": "qux"}
    assert cfgs[0].trusted is True
    # Persisted to disk.
    assert MCPManager(config_path=manager.config_path).servers()[0].name == "my srv"

    ws.mcp_server_list.setCurrentRow(0)
    assert ws.mcp_name.text() == "my srv"
    ws.mcp_trusted.setChecked(False)
    ws._mcp_add_or_update()
    assert manager.servers()[0].trusted is False

    ws.mcp_server_list.setCurrentRow(0)
    ws._mcp_remove()
    assert manager.servers() == []
    ws.deleteLater()


def test_test_connection(qapp, tmp_path) -> None:
    ws, manager = _workspace(tmp_path)
    ws.mcp_name.setText("mock")
    ws.mcp_command.setText(sys.executable)
    ws.mcp_args.setText(str(MOCK_SERVER))
    ws._mcp_add_or_update()
    ws.mcp_server_list.setCurrentRow(0)
    ws._mcp_test()
    assert "connected" in ws.mcp_status.text()
    assert manager.status()["mock"] == "connected"
    assert [t.name for t in manager.tools()] == ["echo"]
    manager.close()
    ws.deleteLater()
