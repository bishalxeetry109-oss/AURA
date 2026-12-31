import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QTextCursor
from aura.ui.widgets.code_editor import CodeEditor

NL = chr(10)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _set_cursor(editor, pos):
    cursor = editor.editor.textCursor()
    cursor.setPosition(pos)
    editor.editor.setTextCursor(cursor)


def test_insert_line_below_and_above(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text(f"alpha{NL}beta{NL}")
    _set_cursor(editor, 5)
    editor.insert_line_below()
    assert editor.text() == f"alpha{NL}{NL}beta{NL}"
    assert editor.editor.textCursor().blockNumber() == 1

    editor.set_text(f"alpha{NL}beta{NL}")
    _set_cursor(editor, 6)
    editor.insert_line_above()
    assert editor.text() == f"alpha{NL}{NL}beta{NL}"
    assert editor.editor.textCursor().blockNumber() == 1
    editor.close()


def test_join_lines_respects_punctuation(qapp):
    editor = CodeEditor(None, engine="native")
    text = f"result = foo({NL}    bar,{NL}    baz{NL}){NL}"
    editor.set_text(text)
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(len(text) - 1, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    assert editor.join_lines() is True
    assert editor.text() == f"result = foo(bar, baz){NL}"
    editor.close()


def test_copy_line_up_keeps_cursor_on_original(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text(f"alpha{NL}beta{NL}")
    _set_cursor(editor, 7)
    editor.copy_line_up()
    assert editor.text() == f"alpha{NL}beta{NL}beta{NL}"
    assert editor.editor.textCursor().blockNumber() == 2
    editor.close()


def test_join_lines_on_last_line_returns_false(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("only line")
    cursor = editor.editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.editor.setTextCursor(cursor)
    assert editor.join_lines() is False
    editor.close()
