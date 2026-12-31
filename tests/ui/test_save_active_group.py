"""File → Save saves the focused group's editor, not always group A."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_save_active_editor_uses_focused_group(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("a = 1\n", encoding="utf-8")
    second.write_text("b = 1\n", encoding="utf-8")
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
    editor_a.editor.setPlainText("a = 2\n")
    editor_b.editor.setPlainText("b = 2\n")

    win._active_editor = lambda: editor_b
    win._active_editor_group = lambda: win.editor_tabs_b
    win._save_active_editor()
    qapp.processEvents()
    assert second.read_text(encoding="utf-8") == "b = 2\n"
    assert not editor_b.is_dirty()
    assert editor_a.is_dirty()
    assert first.read_text(encoding="utf-8") == "a = 1\n"

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()


def test_save_as_uses_focused_group(qapp, app_state, tmp_path, monkeypatch) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets import editor_tabs as editor_tabs_module

    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    target = tmp_path / "copied.py"
    first.write_text("a = 1\n", encoding="utf-8")
    second.write_text("b = 1\n", encoding="utf-8")
    monkeypatch.setattr(
        editor_tabs_module.QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), ""),
    )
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
    editor_a.editor.setPlainText("a = 2\n")
    editor_b.editor.setPlainText("b = 2\n")

    win._active_editor = lambda: editor_b
    win._active_editor_group = lambda: win.editor_tabs_b
    win._save_active_editor_as()
    qapp.processEvents()
    assert target.read_text(encoding="utf-8") == "b = 2\n"
    assert editor_a.is_dirty()
    assert first.read_text(encoding="utf-8") == "a = 1\n"

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
