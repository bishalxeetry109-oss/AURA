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


def test_add_cursors_to_line_ends_on_selection(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text(f"alpha{NL}beta{NL}gamma{NL}")
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(len(f"alpha{NL}beta{NL}gamma"), QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    assert editor.add_cursors_to_line_ends() == 3
    assert editor.editor.textCursor().position() == len("alpha")
    assert len(editor.editor._extra_ranges) == 2
    editor.close()
