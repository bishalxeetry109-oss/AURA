"""Save All saves dirty editors across every split group."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_save_all_covers_all_groups(qapp, app_state, tmp_path) -> None:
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
    assert editor_a.is_dirty() and editor_b.is_dirty()

    win._save_all_editors()
    qapp.processEvents()
    assert first.read_text(encoding="utf-8") == "a = 2\n"
    assert second.read_text(encoding="utf-8") == "b = 2\n"
    assert not editor_a.is_dirty() and not editor_b.is_dirty()

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
