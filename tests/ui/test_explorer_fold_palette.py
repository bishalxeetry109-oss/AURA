"""Palette commands for collapsing/expanding explorer folders."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_explorer_collapse_and_expand_commands(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    palette = win._build_command_palette()
    by_id = {cid: (label, cb) for cid, label, cb, _icon in palette._commands}
    assert by_id["collapse_folders"][0] == "Explorer: Collapse Folders in Explorer"
    assert by_id["expand_folders"][0] == "Explorer: Expand All Folders"

    calls: list[str] = []
    win.explorer.tree.collapseAll = lambda: calls.append("collapse")
    win.explorer.tree.expandAll = lambda: calls.append("expand")
    by_id["collapse_folders"][1]()
    by_id["expand_folders"][1]()
    assert calls == ["collapse", "expand"]
    win.close()
