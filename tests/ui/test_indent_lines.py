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


def _select_lines(editor, start: int, end: int) -> None:
    cursor = editor.editor.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)


def test_indent_and_outdent_selection(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("a = 1\nb = 2\nc = 3")
    text = editor.text()
    _select_lines(editor, 0, len(text))
    editor.indent_lines()
    assert editor.text() == "    a = 1\n    b = 2\n    c = 3"
    editor.outdent_lines()
    assert editor.text() == "a = 1\nb = 2\nc = 3"
    editor.set_use_tabs(True)
    _select_lines(editor, 0, len(editor.text()))
    editor.indent_lines()
    assert editor.text().startswith("\ta = 1\n\tb = 2")
    editor.outdent_lines()
    assert editor.text() == "a = 1\nb = 2\nc = 3"
    editor.close()


def test_indent_only_selected_line(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("one\ntwo\nthree")
    _select_lines(editor, 4, 7)
    editor.indent_lines()
    assert editor.text() == "one\n    two\nthree"
    editor.outdent_lines()
    assert editor.text() == "one\ntwo\nthree"
    editor.close()
