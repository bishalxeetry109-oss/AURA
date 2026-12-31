"""Edit → Replace (Ctrl+H) opens the find bar focused on the replace field."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QTextCursor
from aura.ui.widgets.code_editor import CodeEditor


def test_toggle_replace_focuses_replace_field(qapp) -> None:
    editor = CodeEditor(engine="native")
    editor.resize(640, 360)
    editor.show()
    qapp.processEvents()
    editor.set_text("cat cat\n")
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(3, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)

    editor.toggle_replace()
    qapp.processEvents()
    assert not editor.find_bar.isHidden()
    assert editor.find_edit.text() == "cat"
    assert qapp.focusWidget() is editor.replace_edit
    editor.close()
