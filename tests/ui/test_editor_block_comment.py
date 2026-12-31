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


def test_toggle_block_comment_wraps_and_unwraps_selection(qapp):
    editor = CodeEditor("demo.js", engine="native")
    editor.set_text(f"const a = 1;{NL}const b = 2;{NL}")
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(len("const a = 1;"), QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    editor.toggle_block_comment()
    assert editor.text() == f"/*const a = 1;*/{NL}const b = 2;{NL}"
    editor.toggle_block_comment()
    assert editor.text() == f"const a = 1;{NL}const b = 2;{NL}"
    editor.close()


def test_toggle_block_comment_uses_language_tokens(qapp):
    editor = CodeEditor("demo.py", engine="native")
    editor.set_text("x = 1")
    editor.toggle_block_comment()
    assert editor.text() == '"""x = 1"""'
    editor.close()

    editor = CodeEditor("demo.html", engine="native")
    editor.set_text("<p>hi</p>")
    editor.toggle_block_comment()
    assert editor.text() == "<!--<p>hi</p>-->"
    editor.close()
