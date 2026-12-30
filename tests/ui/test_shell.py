from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.theme.tokens import LAYOUT, PANEL
from aura.ui.widgets.explorer_panel import TAB_GIT, TAB_PLAN


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    # Keep the repo-rules autogen worker from writing AGENTS.md/.kilocode
    # files into fixture workspaces mid-test (flaky file counts).
    return MainWindow(state)


def test_shell_dimensions_come_from_tokens(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    # A wide window keeps the window minimums from the token layout.
    win.resize(1700, 1000)
    win.show()
    qapp.processEvents()
    assert win.minimumWidth() == LAYOUT["min_window_width"]
    assert win.minimumHeight() == LAYOUT["min_window_height"]
    assert win.nav_rail.width() == PANEL["rail"]
    # Qoder-style shell: no header bar; the explorer is embedded in the agent page.
    assert not hasattr(win, "header")
    assert win.explorer_panel is not None
    # Cursor-style shell: the agent chat is a right-hand dock, so selecting
    # the agent workspace reveals that dock instead of switching pages.
    win._select_workspace("agent")
    qapp.processEvents()
    assert win.chat_dock.isVisible()
    assert win.chat_dock.widget() is win.chat_panel
    assert win.agent_page is None  # there is no full-screen chat page
    # The editor workspace is the split-editor container, not one tab group.
    win._select_workspace("editor")
    qapp.processEvents()
    assert win.workspace_stack.currentWidget() is win.editor_split_container
    win.close()


def test_rail_buttons_track_workspace(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    # Docks only report isVisible() once the shell is shown.
    win.show()
    qapp.processEvents()
    assert set(win._rail_buttons) == {
        "agent",
        "models",
        "history",
        "settings",
    }
    assert set(win._rail_view_buttons) == {"files", "search", "git", "debug", "extensions", "plan"}
    # Sidebar views open the left Explorer dock on that tab (VS Code parity).
    win._open_sidebar_view("git")
    assert win.explorer_dock.isVisible()
    assert win.explorer_panel.current_tab() == TAB_GIT
    assert win._rail_view_buttons["git"].isChecked()
    assert not win._rail_view_buttons["files"].isChecked()
    # The editor workspace has no dedicated rail button; it is reached via
    # the command palette and still gets its own context header.
    win._select_workspace("editor")
    assert win.workspace_stack.currentWidget() is win.editor_split_container
    assert win.context_sidebar.header.label.text() == "EDITOR"
    win.close()


def test_rail_buttons_are_icon_only_with_tooltips(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    buttons = dict(win._rail_buttons)
    buttons.update(win._rail_view_buttons)
    for name, btn in buttons.items():
        text = btn.text()
        assert "\n" not in text, f"rail button {name} must be icon-only"
        has_visual = not btn.icon().isNull() or bool(text.strip())
        assert has_visual, f"rail button {name} lost its icon/glyph"
        assert btn.toolTip(), f"rail button {name} must keep a tooltip"
        assert btn.width() == PANEL["rail_button"] and btn.height() == PANEL["rail_button"]
        assert btn.iconSize().width() <= 15 and btn.iconSize().height() <= 15
    win.close()


def test_chat_icon_lives_on_primary_activity_rail(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert "agent" in win._rail_buttons
    chat_btn = win.chat_toggle_button
    assert chat_btn is win._rail_buttons["agent"]
    assert chat_btn.isCheckable() and chat_btn.isChecked()
    assert not chat_btn.icon().isNull()
    assert chat_btn.toolTip()
    assert not hasattr(win, "dock_rail")
    win.close()


def test_plan_rail_opens_sidebar_plan_page(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._open_sidebar_view("plan")
    qapp.processEvents()
    assert win.explorer_dock.isVisible()
    assert win.explorer_panel.current_tab() == TAB_PLAN
    assert win._rail_view_buttons["plan"].isChecked()

    steps = [
        {"content": "First step", "status": "completed"},
        {"content": "Second step", "status": "in_progress"},
        {"content": "Third step", "status": "pending"},
    ]
    win.chat_panel.update_plan_sidebar(steps)
    assert [s["content"] for s in win.plan_panel.steps()] == [
        "First step",
        "Second step",
        "Third step",
    ]
    assert win.plan_panel.progress_label.text() == "1/3 done"
    assert win.plan_panel.progress_bar.value() == 1
    assert win.plan_panel.execute_button.isVisible()

    calls: list[str] = []
    win.chat_panel._execute_active_plan = lambda: calls.append("exec")  # type: ignore[method-assign]
    win.plan_panel.execute_button.click()
    assert calls == ["exec"]
    win.close()


def test_context_sidebar_shows_real_project_and_files(qapp, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    target = ws / "alpha.py"
    target.write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.open_workspace(str(ws))
    win.editor_tabs.open_file(str(target))
    win._select_workspace("editor")
    qapp.processEvents()

    texts = win.context_sidebar.label_texts()
    assert str(ws.resolve()) in texts
    assert "alpha.py" in texts
    assert "OPEN FILES" in texts

    win._select_workspace("agent")
    texts = win.context_sidebar.label_texts()
    assert "AGENT STATUS" in texts
    assert "MODE" in texts
    win.close()


def test_context_toggle_and_actions(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    # Context toggle drives the left Explorer dock (VS Code Ctrl+B parity).
    assert win.explorer_dock.isVisible()
    win._toggle_context()
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    win._toggle_context()
    qapp.processEvents()
    assert win.explorer_dock.isVisible()

    calls: list[str] = []
    win.editor_tabs.open_file = lambda path: calls.append(path)  # type: ignore[method-assign]
    win._on_context_action("agent.new")
    assert win.context_sidebar.current_key() == "agent"
    assert win._current_workspace == "agent"
    assert win.chat_toggle_button.isChecked()
    win.close()


def test_spatial_view_presets_and_highlight(qapp) -> None:
    from aura.ui.widgets.spatial_map import CAMERA_PRESETS, SpatialArchitectureWidget

    widget = SpatialArchitectureWidget()
    widget.show()
    qapp.processEvents()

    # Camera presets move the canvas camera.
    widget.view_combo.setCurrentText("Top")
    assert (widget.canvas._yaw, widget.canvas._pitch, widget.canvas._zoom) == CAMERA_PRESETS["Top"]
    widget.view_combo.setCurrentText("Horizon")
    assert widget.canvas._zoom == CAMERA_PRESETS["Horizon"][2]

    # Highlight search dims non-matching islands and elevates matches.
    nodes = widget.canvas._nodes
    assert nodes, "default scene should contain nodes"
    widget.filter_edit.setText(nodes[0].label)
    assert widget.canvas._filter == nodes[0].label.strip().lower()
    assert widget.canvas._node_matches_filter(nodes[0])
    assert not all(widget.canvas._node_matches_filter(n) for n in nodes)
    widget.filter_edit.setText("")
    assert all(widget.canvas._node_matches_filter(n) for n in nodes)
    widget.close()


def test_chrome_visible_and_sidebar_explorer_git(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    # Full chrome: rail, menu bar and status bar stay visible.
    assert win.nav_rail.isVisible()
    assert win.menuBar().isVisible()
    assert win.statusBar().isVisible()
    # The chat lives in the right-hand dock, not in a central page.
    assert win.agent_page is None
    assert win.chat_dock.widget() is win.chat_panel
    # The explorer panel is embedded in the agent page (Devin-style).
    assert win.explorer_panel is not None
    win._select_workspace("git")
    qapp.processEvents()
    assert win.explorer_panel.current_tab() == TAB_GIT
    win.close()
