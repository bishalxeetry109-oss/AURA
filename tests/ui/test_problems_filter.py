import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.problems_panel import ProblemsPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


ROWS = [
    {"severity": 1, "message": "undefined name x", "source": "pyflakes", "path": "/a/app.py", "line": 3},
    {"severity": 2, "message": "unused import os", "source": "pyflakes", "path": "/a/app.py", "line": 8},
    {"severity": 1, "message": "bad syntax", "source": "lsp", "path": "/a/other.py", "line": 1},
]


def test_problems_filter_by_text_and_severity(qapp):
    panel = ProblemsPanel()
    panel.set_problems(ROWS)
    assert panel.table.rowCount() == 3
    assert panel.errors_button.text() == "Errors · 2"
    assert panel.warnings_button.text() == "Warnings · 1"
    assert not panel.table.item(0, 0).icon().isNull()
    assert panel.table.item(0, 0).foreground().color().isValid()
    assert panel.table.item(0, 0).text() == "Error"
    assert panel.table.item(1, 0).text() == "Error"
    assert panel.table.item(2, 0).text() == "Warning"
    panel.filter_edit.setText("unused")
    qapp.processEvents()
    assert panel.table.rowCount() == 1
    assert "unused" in panel.table.item(0, 1).text()
    panel.filter_edit.setText("")
    qapp.processEvents()
    panel.warnings_button.setChecked(False)
    qapp.processEvents()
    assert panel.table.rowCount() == 2
    panel.errors_button.setChecked(False)
    qapp.processEvents()
    assert panel.table.rowCount() == 0
    panel.errors_button.setChecked(True)
    qapp.processEvents()
    assert panel.table.rowCount() == 2
    panel.close()


def test_problem_activation_after_filter(qapp):
    panel = ProblemsPanel()
    seen = []
    panel.problem_activated.connect(lambda path, line: seen.append((path, line)))
    panel.set_problems(ROWS)
    panel.filter_edit.setText("syntax")
    qapp.processEvents()
    panel._on_row_activated(0, 0)
    assert seen == [("/a/other.py", 1)]
    panel.close()


def test_problems_escape_clears_filter(qapp):
    from aura.ui.qt import QEvent, QKeyEvent, Qt

    panel = ProblemsPanel()
    panel.set_problems(ROWS)
    panel.filter_edit.setText("unused")
    qapp.processEvents()
    assert panel.table.rowCount() == 1
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert panel.eventFilter(panel.filter_edit, event) is True
    qapp.processEvents()
    assert panel.filter_edit.text() == ""
    assert panel.table.rowCount() == 3
    panel.close()
