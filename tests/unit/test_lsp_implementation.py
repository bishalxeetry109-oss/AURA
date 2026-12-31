"""LSP Go to Implementation plumbing."""
from __future__ import annotations

from aura.core.lsp_bridge import LSPBridge
from aura.core.lsp_client import LSPClient


class _FakeClient:
    def implementation(self, path, line, column, timeout=10.0):
        return [{"uri": "file:///impl.py", "range": {"start": {"line": 4, "character": 0}}}]  # noqa: E501


def test_lsp_client_exposes_implementation() -> None:
    assert callable(getattr(LSPClient, "implementation", None))


def test_bridge_dispatches_implementation() -> None:
    bridge = LSPBridge(_FakeClient())
    assert bridge.supports("implementation")
    result = bridge.request("implementation", "/tmp/x.py", {"line": 1, "character": 2})
    assert result["ok"] is True
    assert result["result"][0]["uri"] == "file:///impl.py"


def test_bridge_reports_missing_client() -> None:
    bridge = LSPBridge(None)
    assert bridge.supports("implementation") is False
    result = bridge.request("implementation", "/tmp/x.py", {"line": 0, "character": 0})
    assert result["ok"] is False
