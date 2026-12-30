import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor

NL = chr(10)
TAB = chr(9)
SP = chr(32)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_convert_indentation_spaces_and_tabs(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_tab_width(4)
    editor.set_text(f"{TAB}x{NL}{SP * 4}y{NL}")
    assert editor.convert_indentation(False) == 1
    assert editor.text() == f"{SP * 4}x{NL}{SP * 4}y{NL}"
    assert editor.convert_indentation(True) == 2
    assert editor.text() == f"{TAB}x{NL}{TAB}y{NL}"
    editor.close()
