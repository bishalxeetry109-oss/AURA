import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_transpose_characters_mid_line_and_at_end(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("ab")
    cursor = editor.editor.textCursor()
    cursor.setPosition(1)
    editor.editor.setTextCursor(cursor)
    assert editor.transpose_characters() is True
    assert editor.text() == "ba"
    assert editor.editor.textCursor().position() == 2

    editor.set_text("abcd")
    cursor = editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    editor.editor.setTextCursor(cursor)
    assert editor.transpose_characters() is True
    assert editor.text() == "abdc"
    editor.close()
