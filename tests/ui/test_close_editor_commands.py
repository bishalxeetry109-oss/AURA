"""File menu and palette commands for closing editors."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def _window(tmp_path: Path):
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def _open_files(win, tmp_path: Path, count: int) -> list[str]:
    paths = []
    for i in range(count):
        target = tmp_path / f"file{i}.py"
        target.write_text(f"value = {i}\n", encoding="utf-8")
        win.editor_tabs.open_file(str(target))
        paths.append(str(target))
    return paths


def test_file_menu_exposes_close_commands(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    file_menu = None
    for menu_action in win.menuBar().actions():
        if menu_action.menu() is not None and menu_action.text().replace("&", "") == "File":
            file_menu = menu_action.menu()
            break
    assert file_menu is not None
    actions = {action.text(): action for action in file_menu.actions()}
    for label in (
        "Close Editor",
        "Close Other Editors",
        "Close Editors to the Right",
        "Close Editors to the Left",
        "Close Saved Editors",
        "Close All Editors",
    ):
        assert label in actions
    assert actions["Close Editor"].shortcut().toString() == "Ctrl+W"

    palette = win._build_command_palette()
    ids = [command[0] for command in palette._commands]
    for command_id in ("close_editor", "close_others", "close_to_right", "close_to_left", "close_all"):
        assert command_id in ids
    win.close()


def test_close_other_editors_keeps_current_tab(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    _open_files(win, tmp_path, 4)
    qapp.processEvents()
    keep = win.editor_tabs.widget(2)
    win.editor_tabs.setCurrentIndex(2)

    win._close_other_editors()
    qapp.processEvents()
    assert win.editor_tabs.count() == 1
    assert win.editor_tabs.currentWidget() is keep
    win.close()


def test_close_to_right_and_left_target_active_tab(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    _open_files(win, tmp_path, 4)
    qapp.processEvents()
    win.editor_tabs.setCurrentIndex(2)

    win._close_editors_to_the_right()
    qapp.processEvents()
    assert win.editor_tabs.count() == 3

    win.editor_tabs.setCurrentIndex(1)
    win._close_editors_to_the_left()
    qapp.processEvents()
    assert win.editor_tabs.count() == 2
    win.close()


def test_close_active_and_close_all_editors(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    _open_files(win, tmp_path, 3)
    qapp.processEvents()

    win._close_active_editor()
    qapp.processEvents()
    assert win.editor_tabs.count() == 2

    win._close_all_editors()
    qapp.processEvents()
    assert win.editor_tabs.count() == 0
    win.close()


def test_close_commands_follow_focused_group(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.resize(1280, 800)
    win.show()
    _open_files(win, tmp_path, 2)
    second = tmp_path / "split.py"
    second.write_text("split = True\n", encoding="utf-8")
    win._open_in_split_group(str(second))
    qapp.processEvents()
    assert win.editor_tabs_b.count() == 1

    win._active_editor_group = lambda: win.editor_tabs_b
    win._close_all_editors()
    qapp.processEvents()
    assert win.editor_tabs_b.count() == 0
    assert win.editor_tabs.count() == 2

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
