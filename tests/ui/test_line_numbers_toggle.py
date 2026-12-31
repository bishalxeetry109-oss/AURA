"""View: Toggle Line Numbers hides and restores the gutter."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.code_editor import CodeEditor


def test_code_editor_toggles_gutter(qapp) -> None:
    editor = CodeEditor(engine="native")
    editor.resize(600, 300)
    editor.set_text("x = 1\ny = 2\n")
    widget = editor.editor
    assert widget.line_number_area_size().width() > 0
    assert not widget._gutter.isHidden()

    editor.set_line_numbers_visible(False)
    assert editor.line_numbers_visible() is False
    assert widget.line_number_area_size().width() == 0
    assert widget._gutter.isHidden()

    editor.set_line_numbers_visible(True)
    assert editor.line_numbers_visible() is True
    assert widget.line_number_area_size().width() > 0
    editor.close()


def test_main_window_toggles_and_palette_command(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    source = tmp_path / "sample.py"
    source.write_text("x = 1\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    editor = win.editor_tabs.open_file(str(source))
    qapp.processEvents()

    win._toggle_line_numbers()
    assert editor.line_numbers_visible() is False
    assert win._line_numbers_action.isChecked() is False
    assert app_state.config_service.config.editor.line_numbers is False
    win._toggle_line_numbers()
    assert editor.line_numbers_visible() is True
    assert win._line_numbers_action.isChecked() is True
    assert app_state.config_service.config.editor.line_numbers is True

    palette = win._build_command_palette()
    ids = {cid for cid, _label, _cb, _icon in palette._commands}
    assert "toggle_line_numbers" in ids

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()


def test_toggle_applies_to_all_groups_and_new_editors(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    third = tmp_path / "third.py"
    for path in (first, second, third):
        path.write_text("x = 1\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    editor_a = win.editor_tabs.open_file(str(first))
    qapp.processEvents()
    win._open_in_split_group(str(second))
    qapp.processEvents()
    editor_b = win.editor_tabs_b.current_editor()
    assert editor_a is not None and editor_b is not None

    win._toggle_line_numbers()
    assert editor_a.line_numbers_visible() is False
    assert editor_b.line_numbers_visible() is False

    editor_c = win.editor_tabs.open_file(str(third))
    qapp.processEvents()
    assert editor_c.line_numbers_visible() is False

    win._toggle_line_numbers()
    assert editor_a.line_numbers_visible() is True
    assert editor_b.line_numbers_visible() is True
    assert editor_c.line_numbers_visible() is True

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
