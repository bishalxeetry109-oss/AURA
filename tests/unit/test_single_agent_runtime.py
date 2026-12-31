"""Stage 02 architecture guard: Kilo ACP is the only chat agent runtime."""
from __future__ import annotations

import importlib.util


def test_removed_custom_agent_modules_are_gone() -> None:
    assert importlib.util.find_spec("aura.ui.widgets.local_agent_worker") is None
    assert importlib.util.find_spec("aura.ui.widgets.local_chat_worker") is None
    assert importlib.util.find_spec("aura.core.local_agent_prompt") is None


def test_chat_panel_has_no_direct_local_route() -> None:
    try:
        from aura.ui.widgets.chat_panel import ChatPanel
    except Exception:
        return
    assert not hasattr(ChatPanel, "_should_use_direct_local_chat")
    assert not hasattr(ChatPanel, "_should_use_direct_local_agent")


def test_custom_agent_tool_servers_are_gone() -> None:
    assert importlib.util.find_spec("aura.integrations.ide_context_server") is None
    assert importlib.util.find_spec("aura.integrations.proposal_tool_server") is None
    assert importlib.util.find_spec("aura.core.tool_profile") is None
