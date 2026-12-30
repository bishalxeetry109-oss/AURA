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


def test_delete_all_left_and_right(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("alpha beta gamma")
    cursor = editor.editor.textCursor()
    cursor.setPosition(8)
    editor.editor.setTextCursor(cursor)
    editor.delete_all_left()
    assert editor.text() == "ta gamma"

    cursor = editor.editor.textCursor()
    cursor.setPosition(2)
    editor.editor.setTextCursor(cursor)
    editor.delete_all_right()
    assert editor.text() == "ta"
    editor.close()
