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


def test_add_next_occurrence_adds_extra_cursor(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("item = 1\nitem = 2\nitem = 3\n")
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(4, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    assert editor.add_next_occurrence() is True
    assert len(editor.editor._extra_ranges) == 1
    assert editor.add_next_occurrence() is True
    assert len(editor.editor._extra_ranges) == 2
    editor.close()
