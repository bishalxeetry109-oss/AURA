"""Go to Definition to the Side (Ctrl+K F12)."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_go_to_definition_opens_in_split_group(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    source = tmp_path / "main.py"
    target = tmp_path / "lib.py"
    source.write_text("from lib import thing\nthing()\n", encoding="utf-8")
    target.write_text("def thing():\n    return 1\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.editor_tabs.open_file(str(source))
    editor = win.editor_tabs.current_editor()
    assert editor is not None
    editor.goto_definition = lambda line, col: editor.definition_reached.emit(str(target), 2, 1)
    win._go_to_definition_to_side()
    qapp.processEvents()
    assert win.editor_tabs_b.isVisible()
    side = win.editor_tabs_b.current_editor()
    assert side is not None and side.path.endswith("lib.py")
    assert side.get_cursor_position().get("line") == 2
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
