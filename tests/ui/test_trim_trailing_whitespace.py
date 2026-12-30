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


def test_trim_trailing_whitespace_removes_trailing_spaces_and_tabs(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("alpha   \nbeta\t\n   \ngamma\n")
    changed = editor.trim_trailing_whitespace()
    assert changed == 3
    assert editor.text() == "alpha\nbeta\n\ngamma\n"
    assert editor.trim_trailing_whitespace() == 0
    editor.close()
