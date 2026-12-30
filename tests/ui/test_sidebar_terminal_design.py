from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.widgets.terminal_panel import TerminalPanel


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_terminal_panel_has_vscode_tab_corner_and_compact_prompt(qapp, tmp_path: Path) -> None:
    panel = TerminalPanel()
    panel.set_cwd(str(tmp_path))
    active = panel._active
    assert active is not None
    active.output.setPlainText("hello")
    panel.clear_current()
    assert active.output.toPlainText() == ""
    assert panel.new_tool_button.toolTip() == "New terminal"
    assert panel.clear_tool_button.toolTip() == "Clear terminal"
    assert panel.stop_tool_button.toolTip() == "Kill running process"
    assert active.cwd_label.toolTip() == str(tmp_path)
    assert active.cwd_label.objectName() == "terminalCwd"
    panel.close()


def test_explorer_workspace_header_and_actions(qapp, tmp_path: Path) -> None:
    project = tmp_path / "sampleapp"
    project.mkdir()
    win = _window(tmp_path)
    win.explorer_panel.set_root(str(project))
    qapp.processEvents()
    panel = win.explorer_panel
    assert panel.project_name_label.text() == "SAMPLEAPP"
    assert panel.project_path_label.text() == str(tmp_path)
    assert panel.project_path_label.objectName() == "projectSelectorPath"
    explorer_tree = win.explorer
    assert explorer_tree.filter_edit.objectName() == "explorerFilterInput"
    assert len(explorer_tree._themed_buttons) >= 5
    for button, _icon_name in explorer_tree._themed_buttons:
        assert button.width() == 22 and button.height() == 22
    win.close()
