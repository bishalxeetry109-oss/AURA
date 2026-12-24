import time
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
from aura.ui.widgets.explorer_panel import TAB_GIT


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    # Keep the repo-rules autogen worker from writing AGENTS.md/.kilocode
    # files into fixture workspaces mid-test (flaky file counts).
    state.config_service.config.ai.repo_rules_autogen = False
    return MainWindow(state)


def _wait_workspace_index(qapp, win: MainWindow, timeout: float = 5.0) -> None:
    """Spin the event loop until the background workspace-index scan lands."""
    deadline = time.monotonic() + timeout
    while win._workspace_index_pending and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()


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
    assert set(win._rail_view_buttons) == {"files", "search", "git", "plan"}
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
        assert btn.width() == 40 and btn.height() == 40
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
    assert win._rail_buttons["agent"].isChecked()
    win.close()


def test_agent_sidebar_shows_workspace_index_and_entrypoints(qapp, tmp_path: Path) -> None:
    ws = tmp_path / "proj"
    (ws / "src").mkdir(parents=True)
    (ws / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (ws / "src" / "util.py").write_text("x = 1\n", encoding="utf-8")
    (ws / "package.json").write_text("{}\n", encoding="utf-8")
    noise = ws / "node_modules" / "pkg"
    noise.mkdir(parents=True)
    (noise / "index.js").write_text("noise\n", encoding="utf-8")

    win = _window(tmp_path)
    win.open_workspace(str(ws))
    win._select_workspace("agent")
    _wait_workspace_index(qapp, win)

    texts = win.context_sidebar.label_texts()
    assert "WORKSPACE INDEX" in texts
    assert any("3 files" in t for t in texts)
    assert any("Python" in t for t in texts)
    # Entry points render as clickable file buttons (QPushButton with a
    # two-space-prefixed label), not labels.
    from aura.ui.qt import QPushButton

    file_names = [
        b.text().strip()
        for b in win.context_sidebar.findChildren(QPushButton)
        if b.objectName() == "kali-btn-ghost-3d" and b.text().strip()
    ]
    assert "main.py" in file_names
    assert "package.json" in file_names
    # Clicking an entry point opens it in the editor (absolute path).
    opened: list[str] = []
    win.editor_tabs.open_file = lambda path: opened.append(path)  # type: ignore[method-assign]
    win.context_sidebar.file_activated.emit(str(ws / "main.py"))
    assert opened == [str(ws / "main.py")]
    win.close()


def test_workspace_index_cache_invalidates_on_reindex(qapp, tmp_path: Path) -> None:
    ws = tmp_path / "proj"
    ws.mkdir()
    (ws / "a.py").write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.open_workspace(str(ws))
    win._select_workspace("agent")
    _wait_workspace_index(qapp, win)
    assert win._workspace_index(ws).file_count == 1
    (ws / "b.py").write_text("y = 2\n", encoding="utf-8")
    # Cached value is stale until the reindex action clears it.
    assert win._workspace_index(ws).file_count == 1
    win._on_context_action("memory.refresh")
    _wait_workspace_index(qapp, win)
    assert win._workspace_index(ws).file_count == 2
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
