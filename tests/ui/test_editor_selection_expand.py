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


def test_expand_selection_word_then_line_and_shrink(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("foo bar")
    cursor = editor.editor.textCursor()
    cursor.setPosition(1)
    editor.editor.setTextCursor(cursor)

    assert editor.expand_selection() is True
    assert editor.editor.textCursor().selectedText() == "foo"
    assert editor.expand_selection() is True
    assert editor.editor.textCursor().selectedText() == "foo bar"
    assert editor.expand_selection() is False

    assert editor.shrink_selection() is True
    assert editor.editor.textCursor().selectedText() == "foo"
    assert editor.shrink_selection() is False
    editor.close()


def test_expand_selection_to_enclosing_brackets(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("call(alpha, beta)")
    cursor = editor.editor.textCursor()
    cursor.setPosition(5)
    cursor.setPosition(10, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)

    assert editor.expand_selection() is True
    assert editor.editor.textCursor().selectedText() == "(alpha, beta)"
    editor.close()
