"""/export writes the visible chat transcript to a Markdown file."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.chat_panel import ChatPanel


def test_slash_export_writes_workspace_relative_file(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel._append_html("hello <b>agent</b>")
    assert panel._handle_slash_command("/export exported-chat.md") is True
    target = Path(app_state.workspace.root) / "exported-chat.md"
    assert target.exists()
    body = target.read_text(encoding="utf-8")
    assert "hello agent" in body
    panel.close()


def test_slash_export_rejects_empty_transcript(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    assert panel._handle_slash_command("/export should-not-exist.md") is True
    assert not (Path(app_state.workspace.root) / "should-not-exist.md").exists()
    panel.close()
