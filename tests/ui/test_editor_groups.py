from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_three_editor_groups_toggle_independently(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert win._editor_groups() == [
        win.editor_tabs,
        win.editor_tabs_b,
        win.editor_tabs_c,
        win.editor_tabs_d,
        win.editor_tabs_e,
    ]
    assert not win.editor_tabs_b.isVisible()
    assert not win.editor_tabs_c.isVisible()

    win._toggle_split_editor()
    qapp.processEvents()
    assert win.editor_tabs_b.isVisible()
    assert not win.editor_tabs_c.isVisible()
    assert win.editor_tabs_b.count() >= 1

    win._toggle_third_editor_group()
    qapp.processEvents()
    assert win.editor_tabs_b.isVisible()
    assert win.editor_tabs_c.isVisible()
    assert win.editor_tabs_c.count() >= 1

    win._toggle_split_editor()
    qapp.processEvents()
    assert not win.editor_tabs_b.isVisible()
    assert win.editor_tabs_c.isVisible()

    win._toggle_third_editor_group()
    qapp.processEvents()
    assert not win.editor_tabs_c.isVisible()
    win.close()


def test_open_in_split_group_and_breakpoint_relay(qapp, tmp_path: Path) -> None:
    target = tmp_path / "sample.py"
    target.write_text("print('hi')\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._open_in_split_group(str(target))
    qapp.processEvents()
    assert win.editor_tabs_b.isVisible()
    editor = win.editor_tabs_b.current_editor()
    assert editor is not None and editor.path == str(target.resolve())
    editor.toggle_breakpoint(1)
    assert win.run_debug_panel.lines_for(str(target.resolve())) == [1]
    win.close()


def test_fourth_editor_group_toggles(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert len(win._editor_groups()) == 5
    assert not win.editor_tabs_d.isVisible()

    win._toggle_fourth_editor_group()
    qapp.processEvents()
    assert win.editor_tabs_d.isVisible()
    assert win.editor_tabs_d.count() >= 1

    win._toggle_fourth_editor_group()
    qapp.processEvents()
    assert not win.editor_tabs_d.isVisible()
    win.close()


def test_vertical_split_editor_group_toggles(qapp, tmp_path: Path) -> None:
    target = tmp_path / "bottom.py"
    target.write_text("print('bottom')\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert not win.editor_tabs_e.isVisible()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    win._toggle_vertical_split_editor()
    qapp.processEvents()
    assert win.editor_tabs_e.isVisible()
    side = win.editor_tabs_e.current_editor()
    assert side is not None and side.path == str(target.resolve())
    win._toggle_vertical_split_editor()
    qapp.processEvents()
    assert not win.editor_tabs_e.isVisible()
    win.close()
