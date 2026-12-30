import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QPlainTextEdit
from aura.ui.widgets.highlighter import BRACKET_COLORS, PygmentsHighlighter


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_bracket_pair_colorization_runs(qapp) -> None:
    edit = QPlainTextEdit()
    highlighter = PygmentsHighlighter(edit.document(), "app.py")
    edit.setPlainText("def f(items):\n    return {'a': [1, (2 + 3)]}\n")
    highlighter.rehighlight()
    assert len(BRACKET_COLORS) >= 4
    assert edit.toPlainText().startswith("def f(items):")
    edit.close()
