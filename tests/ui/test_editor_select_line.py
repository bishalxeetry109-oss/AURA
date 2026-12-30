import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor

NL = chr(10)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_select_line_selects_current_line_content(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text(f"alpha{NL}beta gamma{NL}delta{NL}")
    cursor = editor.editor.textCursor()
    cursor.setPosition(len("alpha") + 1 + 2)
    editor.editor.setTextCursor(cursor)
    assert editor.select_line() is True
    assert editor.editor.textCursor().selectedText() == "beta gamma"
    editor.close()


def test_select_line_returns_false_on_empty_line(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text(f"alpha{NL}{NL}delta")
    cursor = editor.editor.textCursor()
    cursor.setPosition(len("alpha") + 1)
    editor.editor.setTextCursor(cursor)
    assert editor.select_line() is False
    editor.close()
