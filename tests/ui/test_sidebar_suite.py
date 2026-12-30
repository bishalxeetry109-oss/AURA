"""Sidebar Suite 2.0: unified sidebar chrome across every view."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.qss.sidebar_suite import sidebar_suite_qss
from aura.ui.theme.tokens import build_qss, tokens_for


def _window(tmp_path: Path):
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_sidebar_suite_layer_is_present_and_balanced_for_every_theme() -> None:
    for name in ("dark", "light", "kali", "cursor", "cyber", "aurora"):
        suite = sidebar_suite_qss(name, tokens_for(name))
        assert "Sidebar Suite 2.0" in suite
        assert "QWidget#dockTitleBar" in suite
        assert "QToolButton#explorerTabButton:checked" in suite
        assert "QPushButton#gitCommitButton" in suite
        assert "QToolButton#explorerTabButton:focus" in suite
        assert "QToolButton#extensionAction" in suite
        assert "QFrame#paletteDivider" in suite
        full = build_qss(name)
        assert "Sidebar Suite 2.0" in full
        assert full.count("{") == full.count("}")


def test_explorer_view_switcher_is_visible_in_the_shell(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    panel = win.explorer_panel
    assert panel._view_row is not None and panel._view_row.isVisible()
    assert set(panel._view_buttons) == {"files", "search", "git", "debug", "extensions", "plan"}
    heights = {btn.height() for btn in panel._view_buttons.values()}
    assert len(heights) == 1 and 24 <= next(iter(heights)) <= 30
    for btn in panel._view_buttons.values():
        assert not btn.icon().isNull()
        assert btn.toolTip()
    panel.switch_tab("git")
    qapp.processEvents()
    assert panel._view_buttons["git"].isChecked()
    assert not panel._view_buttons["files"].isChecked()
    win.close()


def test_project_selector_card_shows_folder_tile_and_path(qapp, tmp_path: Path) -> None:
    from aura.ui.qt import QLabel

    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    panel = win.explorer_panel
    panel.set_root(str(tmp_path))
    qapp.processEvents()
    tiles = panel._selector.findChildren(QLabel, "projectSelectorTile")
    assert len(tiles) == 1
    assert panel.project_path_label.isVisible()
    assert panel.project_path_label.text() == str(tmp_path.parent)
    win.close()


def test_sidebar_headers_keep_dock_title_in_sync(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._open_sidebar_view("extensions")
    qapp.processEvents()
    assert win._explorer_title_label.text() == "Extensions"
    win._open_sidebar_view("plan")
    qapp.processEvents()
    assert win._explorer_title_label.text() == "Plan"
    win.close()


def test_intelligence_page_uses_shared_header_and_glass_toolbar(qapp) -> None:
    from aura.ui.qt import QFrame
    from aura.ui.widgets.spatial_map import SpatialArchitectureWidget

    widget = SpatialArchitectureWidget()
    assert widget.page_header.title_label.text() == "Project Intelligence"
    toolbars = widget.findChildren(QFrame, "intelToolbar")
    assert len(toolbars) == 1
    assert widget.filter_edit.objectName() == "intelFilterInput"
    widget.close()


def test_output_panel_uses_styled_channel_tabs(qapp) -> None:
    from aura.ui.widgets.output_panel import OutputPanel

    panel = OutputPanel()
    assert panel.tabs.objectName() == "outputChannels"
    panel.close()


def test_agent_sessions_rail_empty_state_and_footer(qapp) -> None:
    from aura.ui.widgets.sessions_sidebar import SessionsSidebar

    sidebar = SessionsSidebar()
    sidebar.refresh(None, "")
    assert sidebar.empty_icon.objectName() == "sessionsEmptyIcon"
    assert sidebar.version_label.text() == "v1.0.0"
    sidebar.close()


def test_agent_plan_rail_has_progress_header(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.chat_panel.update_plan_sidebar(
        [
            {"content": "First", "status": "completed"},
            {"content": "Second", "status": "in_progress"},
        ]
    )
    assert win.chat_panel.plan_rail_progress.text() == "1/2 done"
    win.close()


def test_explorer_filter_takes_the_full_sidebar_row(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert win.explorer.filter_edit.width() >= 150
    assert len(win.explorer._themed_buttons) >= 5
    win.close()


def test_debug_console_tolerates_viewport_events_at_startup(qapp) -> None:
    from aura.ui.qt import QEvent
    from aura.ui.widgets.debug_console import DebugConsole

    console = DebugConsole()
    qapp.sendEvent(console.output.viewport(), QEvent(QEvent.Type.Resize))
    console.close()


def test_settings_navigation_cards_are_tall_enough_for_two_lines(qapp) -> None:
    from aura.core.config import AppConfig
    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    workspace = SettingsWorkspace(AppConfig())
    workspace.resize(900, 600)
    workspace.show()
    qapp.processEvents()
    nav = workspace.navigation
    assert nav.sizeHintForRow(0) >= 48
    workspace.close()


def test_command_palette_has_framed_chrome(qapp) -> None:
    from aura.ui.qt import QFrame
    from aura.ui.widgets.command_palette import CommandPalette

    palette = CommandPalette()
    dividers = [
        frame
        for frame in palette.findChildren(QFrame, "paletteDivider")
        if frame.height() == 1
    ]
    assert len(dividers) == 2
    palette.close()


def test_git_panel_uses_designed_diff_empty_state(qapp) -> None:
    from aura.ui.theme.tokens import tokens_for
    from aura.ui.widgets.git_panel import GitPanel

    panel = GitPanel()
    panel.apply_theme(tokens_for("dark"))
    assert not panel.diff_empty.isHidden()
    assert panel.diff_view.isHidden()
    panel._set_diff_text("--- a.py\n+++ b.py\n@@ -1 +1 @@\n-old\n+new\n")
    assert panel.diff_view.isHidden() is False
    assert panel.diff_empty.isHidden()
    panel._set_diff_text("")
    assert panel.diff_view.isHidden()
    assert panel.diff_empty.isHidden() is False
    panel.close()


def test_tasks_panel_uses_designed_output_empty_state(qapp) -> None:
    from aura.ui.widgets.tasks_panel import TasksPanel

    panel = TasksPanel()
    assert not panel.output_empty_page.isHidden()
    assert panel.output.isHidden()
    panel.output.setPlainText("task output ready")
    assert panel.output.isHidden() is False
    assert panel.output_empty_page.isHidden()
    panel.output.clear()
    assert panel.output.isHidden()
    assert panel.output_empty_page.isHidden() is False
    panel.close()


def test_checks_panel_uses_designed_result_empty_state(qapp) -> None:
    from aura.ui.widgets.checks_panel import ChecksPanel

    panel = ChecksPanel()
    assert not panel.result_empty_page.isHidden()
    assert panel.result_view.isHidden()
    panel.result_view.setPlainText("task output ready")
    assert panel.result_view.isHidden() is False
    assert panel.result_empty_page.isHidden()
    panel.result_view.clear()
    assert panel.result_view.isHidden()
    assert panel.result_empty_page.isHidden() is False
    panel.close()
