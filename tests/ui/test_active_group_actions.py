"""Find and Reopen Closed Editor follow the focused editor group."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_find_targets_focused_group(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("a = 1\n", encoding="utf-8")
    second.write_text("b = 2\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.editor_tabs.open_file(str(first))
    qapp.processEvents()
    win._open_in_split_group(str(second))
    qapp.processEvents()
    editor_a = win.editor_tabs.current_editor()
    editor_b = win.editor_tabs_b.current_editor()
    assert editor_a is not None and editor_b is not None

    win._active_editor = lambda: editor_b
    win._toggle_find()
    qapp.processEvents()
    assert not editor_b.find_bar.isHidden()
    assert editor_a.find_bar.isHidden()

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()


def test_reopen_closed_editor_uses_focused_group(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("a = 1\n", encoding="utf-8")
    second.write_text("b = 2\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.editor_tabs.open_file(str(first))
    qapp.processEvents()
    win._open_in_split_group(str(second))
    qapp.processEvents()
    group_b = win.editor_tabs_b
    group_b.close_tab(group_b.currentIndex(), force=True)
    assert group_b.count() == 0

    win._active_editor_group = lambda: group_b
    win._reopen_closed_editor()
    qapp.processEvents()
    assert group_b.count() == 1
    assert win.editor_tabs.count() == 1

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()


def test_close_workspace_closes_every_group(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("a = 1\n", encoding="utf-8")
    second.write_text("b = 2\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.state.workspace.roots = [tmp_path]
    win.state.workspace.root = tmp_path
    win.editor_tabs.open_file(str(first))
    qapp.processEvents()
    win._open_in_split_group(str(second))
    qapp.processEvents()
    assert win.editor_tabs.count() == 1 and win.editor_tabs_b.count() == 1

    win._close_workspace()
    qapp.processEvents()
    assert all(group.count() == 0 for group in win._editor_groups())
    win.close()
