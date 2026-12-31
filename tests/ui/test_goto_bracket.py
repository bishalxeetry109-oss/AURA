import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QTextCursor
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _cursor_at(editor: CodeEditor, position: int) -> None:
    cursor = editor.editor.textCursor()
    cursor.setPosition(position, QTextCursor.MoveMode.MoveAnchor)
    editor.editor.setTextCursor(cursor)


def test_goto_bracket_pairs(qapp):
    editor = CodeEditor(None, engine="native")
    text = "def f():\n    x = [1, (2, 3)]\n    return x\n"
    editor.set_text(text)
    open_paren = text.index("(")
    _cursor_at(editor, open_paren)
    assert editor.goto_bracket() is True
    assert editor.editor.textCursor().position() == text.index(")")
    assert editor.goto_bracket() is True
    assert editor.editor.textCursor().position() == open_paren

    open_bracket = text.index("[")
    _cursor_at(editor, open_bracket)
    assert editor.goto_bracket() is True
    assert editor.editor.textCursor().position() == text.index("]")
    editor.close()


def test_goto_bracket_returns_false_without_bracket(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("plain text without brackets")
    _cursor_at(editor, 3)
    assert editor.goto_bracket() is False
    editor.close()
