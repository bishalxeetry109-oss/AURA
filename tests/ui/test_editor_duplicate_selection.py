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


def test_duplicate_selection(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("alpha beta")
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    assert editor.duplicate_selection() is True
    assert editor.text() == "alphaalpha beta"
    assert editor.editor.textCursor().selectedText() == "alpha"
    editor.close()


def test_duplicate_selection_requires_selection(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("alpha")
    cursor = editor.editor.textCursor()
    cursor.setPosition(1)
    editor.editor.setTextCursor(cursor)
    assert editor.duplicate_selection() is False
    editor.close()
