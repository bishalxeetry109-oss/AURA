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


def test_fold_and_unfold_at_cursor(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text(f"def f():{NL}    a = 1{NL}    b = 2{NL}")
    widget = editor.editor
    widget.refresh_folds()
    cursor = widget.textCursor()
    cursor.setPosition(widget.document().findBlockByNumber(1).position())
    widget.setTextCursor(cursor)
    assert editor.fold_at_cursor() is True
    assert widget.folded_ranges() == [(0, 2)]
    assert editor.unfold_at_cursor() is True
    assert widget.folded_ranges() == []
    editor.close()
