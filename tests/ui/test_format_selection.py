"""Format Selection keeps surrounding indentation and formats only the selection."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_format_selection_formats_only_selected_lines(qapp, tmp_path) -> None:
    from aura.ui.widgets.editor_tabs import EditorTabs

    source = tmp_path / "sample.py"
    source.write_text(
        "def keep():\n    return 0\n\nx=1   \ny=2   \n\nUNTOUCHED=3   \n",
        encoding="utf-8",
    )
    tabs = EditorTabs()
    tabs.resize(800, 600)
    tabs.show()
    qapp.processEvents()
    editor = tabs.open_file(str(source))
    qapp.processEvents()
    text = editor.text()
    start = text.index("x=1")
    end = text.index("\n\nUNTOUCHED")
    cursor = editor.editor.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(end, cursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    assert editor.format_selection() is True
    after = editor.text()
    assert "x=1   " not in after and "y=2   " not in after
    assert "x = 1" in after and "y = 2" in after
    assert "UNTOUCHED=3   " in after
    assert "def keep():\n    return 0" in after
    tabs.deleteLater()
