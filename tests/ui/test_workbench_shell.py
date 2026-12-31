"""UI-02 workbench shell additions: title chips, rail entry, panel restore."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import SidebarState
from aura.core.state import AppState
from aura.ui.main_window import MainWindow


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_sidebar_state_has_panel_view_default() -> None:
    assert SidebarState().panel_view == "Problems"


def test_titlebar_chips_and_project_intelligence_rail(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    assert win.title_status_chip.text().startswith("\u25cf")
    assert win.title_model_chip.text() == win._model_status_text()
    assert win.title_settings_btn.toolTip() == "Settings"
    assert win._rail_intelligence_button.toolTip().startswith("Project Intelligence")
    win._set_agent_status("Idle")
    assert "Idle" in win.title_status_chip.text()
    win.close()


def test_focus_editor_group_shortcuts_exist(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    assert len(win._group_shortcuts) >= 4
    win._focus_editor_group(1)  # hidden group: announces, does not crash
    assert "not open" in win.statusBar().currentMessage()
    win._focus_editor_group(0)
    win.close()


def test_vertical_split_editor(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._toggle_vertical_split_editor()
    qapp.processEvents()
    assert win.editor_tabs_e.isVisible()
    win._toggle_vertical_split_editor()
    qapp.processEvents()
    assert not win.editor_tabs_e.isVisible()
    win.close()


def test_project_intelligence_page_opens_in_workspace(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    assert win.intelligence_page is not None
    win._select_workspace("intelligence")
    qapp.processEvents()
    assert win.workspace_stack.currentWidget() is win.intelligence_page
    assert win.spatial_widget.parent() is win.intelligence_page
    win.close()


def test_panel_view_is_saved_and_restored(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win._show_panel_tab("Output")
    win._save_sidebar_state(win.state.config_service.config)
    assert win.state.config_service.config.sidebar.panel_view == "Output"
    win._show_panel_tab("Terminal")
    win._restore_panel_view()
    assert win._panel_tabs.tabText(win._panel_tabs.currentIndex()) == "Output"
    win.close()
