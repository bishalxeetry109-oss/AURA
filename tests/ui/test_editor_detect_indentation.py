import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor

NL = chr(10)
TAB = chr(9)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_detect_indentation_spaces(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text(f"def f():{NL}    x = 1{NL}    y = 2{NL}")
    assert editor.detect_indentation() == (4, False)
    assert editor.uses_tabs() is False
    editor.close()


def test_detect_indentation_tabs(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_tab_width(4)
    editor.set_text(f"def f():{NL}{TAB}x = 1{NL}{TAB}y = 2{NL}")
    assert editor.detect_indentation() == (4, True)
    assert editor.uses_tabs() is True
    editor.close()


def test_detect_indentation_returns_none_for_flat_text(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text(f"a = 1{NL}b = 2{NL}")
    assert editor.detect_indentation() is None
    editor.close()
