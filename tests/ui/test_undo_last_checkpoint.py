"""/undo restores the newest workspace checkpoint."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.chat_panel import ChatPanel


def test_slash_undo_restores_newest_checkpoint(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    manager, root = panel._checkpoint_manager()
    assert manager is not None and root is not None
    target = Path(root) / "undo_target.py"
    target.write_text("value = 1\n", encoding="utf-8")
    manager.create(label="agent turn", project_root=root, files=[target])
    target.write_text("value = 2\n", encoding="utf-8")

    assert panel._handle_slash_command("/undo") is True
    assert target.read_text(encoding="utf-8") == "value = 1\n"
    panel.close()


def test_slash_undo_without_checkpoints_reports_status(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    assert panel._handle_slash_command("/undo") is True
    panel.close()


def test_undo_listed_in_slash_autocomplete() -> None:
    from aura.ui.widgets.chat_panel_ui import SLASH_COMMANDS

    assert any(command == "/undo" for command, _ in SLASH_COMMANDS)
