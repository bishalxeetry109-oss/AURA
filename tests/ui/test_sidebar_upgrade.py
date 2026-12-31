"""Sidebar state/collapse upgrade: synced menus, toggles, persistence."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import Qt
from aura.ui.widgets.explorer_panel import TAB_FILES, TAB_GIT, TAB_SEARCH


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_view_menu_actions_stay_in_sync_with_docks(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert win._view_sidebar_action.isChecked()
    assert win._view_agent_action.isChecked()

    win._toggle_explorer_dock()
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    assert not win._view_sidebar_action.isChecked()
    assert not win._rail_view_buttons["files"].isChecked()

    win._view_sidebar_action.trigger()
    qapp.processEvents()
    assert win.explorer_dock.isVisible()
    assert win._view_sidebar_action.isChecked()

    win._toggle_chat_dock()
    qapp.processEvents()
    assert not win.chat_dock.isVisible()
    assert not win._view_agent_action.isChecked()
    win.close()


def test_clicking_active_activity_view_collapses_it(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert win.explorer_panel.current_tab() == TAB_FILES
    win._open_sidebar_view("files")
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    win._open_sidebar_view("files")
    qapp.processEvents()
    assert win.explorer_dock.isVisible()
    assert win.explorer_panel.current_tab() == TAB_FILES
    win.close()


def test_focus_mode_hides_and_restores_nav_rail(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._on_chat_fullscreen(True)
    qapp.processEvents()
    assert not win.nav_rail.isVisible()
    assert not win.explorer_dock.isVisible()
    assert not win.statusBar().isVisible()
    win._on_chat_fullscreen(False)
    qapp.processEvents()
    assert win.nav_rail.isVisible()
    assert win.statusBar().isVisible()
    win.close()


def test_panel_maximize_restores_only_previously_visible_docks(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._show_explorer_dock(False)
    win._show_panel_tab("Output")
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    assert win.chat_dock.isVisible()
    win._toggle_panel_maximize()
    qapp.processEvents()
    assert not win.chat_dock.isVisible()
    win._toggle_panel_maximize()
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    assert win.chat_dock.isVisible()
    win.close()


def test_focus_mode_restores_prior_explorer_visibility(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._show_explorer_dock(False)
    win._on_chat_fullscreen(True)
    qapp.processEvents()
    assert not win.nav_rail.isVisible()
    win._on_chat_fullscreen(False)
    qapp.processEvents()
    assert win.nav_rail.isVisible()
    assert not win.explorer_dock.isVisible()
    win.close()


def test_hiding_panel_while_maximized_keeps_prior_docks(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._show_explorer_dock(False)
    win._show_panel_tab("Output")
    win._toggle_panel_maximize()
    qapp.processEvents()
    win._toggle_dock_panel()
    qapp.processEvents()
    assert not win.terminal_dock.isVisible()
    assert not win.explorer_dock.isVisible()
    assert win.chat_dock.isVisible()
    win.close()


def test_explorer_shows_one_view_and_selector_is_keyboard_focusable(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    panel = win.explorer_panel
    panel.switch_tab(TAB_GIT)
    assert not panel._wraps[TAB_GIT].isHidden()
    assert panel._wraps[TAB_FILES].isHidden()
    assert panel._wraps[TAB_SEARCH].isHidden()
    assert panel._selector.focusPolicy() & Qt.FocusPolicy.StrongFocus

    opened: list[int] = []
    try:
        panel.project_open_requested.disconnect()
    except Exception:
        pass
    panel.project_open_requested.connect(lambda: opened.append(1))
    panel._selector.clicked.emit()
    assert opened == [1]
    win.close()


def test_open_editors_collapse_state_is_exposed(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    assert not win.open_editors.is_collapsed()
    win.open_editors.set_collapsed(True)
    assert win.open_editors.is_collapsed()
    assert win.open_editors.list.isHidden()
    win.open_editors.set_collapsed(False)
    assert not win.open_editors.is_collapsed()
    win.close()


def test_agent_inner_rail_shortcuts_toggle_chats_and_plan(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    chat = win.chat_panel
    assert not chat.sidebar_stack.isVisible()
    chat.toggle_agent_chats()
    qapp.processEvents()
    assert chat.sidebar_stack.isVisible()
    assert chat.current_sidebar_view() == "chats"
    chat.toggle_agent_plan()
    qapp.processEvents()
    assert chat.sidebar_stack.isVisible()
    assert chat.current_sidebar_view() == "plan"
    chat.toggle_agent_plan()
    qapp.processEvents()
    assert not chat.sidebar_stack.isVisible()
    win.close()


def test_explorer_is_owned_only_by_shell_dock(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert win.explorer_dock.widget() is win.explorer_panel
    assert win.chat_panel.sidebar_pages.indexOf(win.explorer_panel) == -1
    win.chat_panel.select_sidebar_view("files")
    qapp.processEvents()
    assert win.chat_panel.current_sidebar_view() == "chats"
    win.close()


def test_opening_agent_rail_widens_dock_then_restores(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    base_width = win.chat_dock.width()
    win.chat_panel.toggle_agent_chats()
    qapp.processEvents()
    assert win.chat_dock.width() >= 560
    win.chat_panel.toggle_agent_chats()
    qapp.processEvents()
    assert abs(win.chat_dock.width() - base_width) <= 40
    win.close()


def test_dock_title_follows_explorer_view_and_uses_icons(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert win._explorer_title_label.text() == "Explorer"
    win._focus_explorer_tab(TAB_GIT)
    assert win._explorer_title_label.text() == "Source Control"
    win._focus_explorer_tab(TAB_SEARCH)
    assert win._explorer_title_label.text() == "Search"
    win._focus_explorer_tab("debug")
    assert win.explorer_panel.current_tab() == "debug"
    assert win._explorer_title_label.text() == "Run and Debug"
    from aura.ui.qt import QToolButton

    title_buttons = win.explorer_dock.titleBarWidget().findChildren(QToolButton)
    assert title_buttons
    assert all(btn.toolTip() for btn in title_buttons)
    assert any(not btn.icon().isNull() for btn in title_buttons)
    win.close()


def test_sidebar_state_saves_and_restores(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._focus_explorer_tab(TAB_GIT)
    win.open_editors.set_collapsed(True)
    qapp.processEvents()
    cfg = win.state.config_service.config
    win._save_sidebar_state(cfg)
    assert cfg.sidebar.explorer_view == TAB_GIT
    assert cfg.sidebar.explorer_visible
    assert cfg.sidebar.open_editors_collapsed
    assert cfg.sidebar.agent_visible

    cfg.sidebar.explorer_view = TAB_SEARCH
    cfg.sidebar.explorer_visible = False
    win._apply_shell_sizes()
    qapp.processEvents()
    assert win.explorer_panel.current_tab() == TAB_SEARCH
    assert not win.explorer_dock.isVisible()
    win.close()
