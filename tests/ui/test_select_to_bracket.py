"""Selection: Select to Bracket selects between a bracket and its pair."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.code_editor import CodeEditor


def test_select_to_bracket_selects_pair(qapp) -> None:
    editor = CodeEditor(engine="native")
    editor.set_text("def f(a, [b]):\n    return a\n")
    widget = editor.editor
    cursor = widget.textCursor()
    cursor.setPosition(6)  # on the '('
    widget.setTextCursor(cursor)
    assert editor.select_to_bracket() is True
    assert widget.textCursor().selectedText() == "(a, [b])"

    cursor = widget.textCursor()
    cursor.setPosition(9)  # on the '['
    widget.setTextCursor(cursor)
    assert editor.select_to_bracket() is True
    assert widget.textCursor().selectedText() == "[b]"
    editor.close()


def test_select_to_bracket_returns_false_without_bracket(qapp) -> None:
    editor = CodeEditor(engine="native")
    editor.set_text("plain text\n")
    cursor = editor.editor.textCursor()
    cursor.setPosition(3)
    editor.editor.setTextCursor(cursor)
    assert editor.select_to_bracket() is False
    editor.close()
