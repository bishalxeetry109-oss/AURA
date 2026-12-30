import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt
from aura.ui.widgets.code_editor import CodeEditor

NL = chr(10)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _key(editor, key, text):
    event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text)
    editor.editor.keyPressEvent(event)


def test_enter_after_block_opener_indents(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("x = {")
    cursor = editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    editor.editor.setTextCursor(cursor)
    _key(editor, Qt.Key.Key_Return, chr(13))
    assert editor.text() == f"x = {{{NL}    "
    editor.close()


def test_enter_between_auto_closed_braces_splits_block(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("{}")
    cursor = editor.editor.textCursor()
    cursor.setPosition(1)
    editor.editor.setTextCursor(cursor)
    _key(editor, Qt.Key.Key_Return, chr(13))
    assert editor.text() == f"{{{NL}    {NL}}}"
    assert editor.editor.textCursor().blockNumber() == 1
    editor.close()


def test_type_closing_bracket_skips_over_auto_pair(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("()")
    cursor = editor.editor.textCursor()
    cursor.setPosition(1)
    editor.editor.setTextCursor(cursor)
    _key(editor, Qt.Key.Key_ParenRight, ")")
    assert editor.text() == "()"
    assert editor.editor.textCursor().position() == 2
    editor.close()


def test_backspace_between_auto_pair_removes_both(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("()")
    cursor = editor.editor.textCursor()
    cursor.setPosition(1)
    editor.editor.setTextCursor(cursor)
    _key(editor, Qt.Key.Key_Backspace, "")
    assert editor.text() == ""
    editor.close()


def test_closing_bracket_at_blank_indented_line_dedents(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("    ")
    cursor = editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    editor.editor.setTextCursor(cursor)
    _key(editor, Qt.Key.Key_BraceRight, "}")
    assert editor.text() == "}"
    editor.close()
