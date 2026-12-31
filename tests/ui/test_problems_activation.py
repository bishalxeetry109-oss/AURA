import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, Qt
from aura.ui.widgets.problems_panel import ProblemsPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_problem_row_activated_emits_location(qapp):
    panel = ProblemsPanel()
    seen: list[tuple[str, int]] = []
    panel.problem_activated.connect(lambda path, line: seen.append((path, line)))
    panel.set_problems(
        [
            {
                "path": "C:/tmp/example.py",
                "line": 7,
                "column": 2,
                "severity": 1,
                "message": "boom",
                "source": "pytest",
            }
        ]
    )
    assert panel.table.rowCount() == 1
    panel.table.cellActivated.emit(0, 1)
    assert seen == [("C:/tmp/example.py", 7)]
    panel._copy_problem_field(0, "message")
    assert QApplication.clipboard().text() == "boom"
    panel.close()


def test_problem_rows_paint_as_glass_slabs(qapp):
    from aura.ui.widgets.problems_panel import _ProblemsRowDelegate

    panel = ProblemsPanel()
    panel.resize(760, 320)
    panel.set_problems(
        [
            {"path": "C:/tmp/example.py", "line": 7, "severity": 1, "message": "boom", "source": "pytest"},
            {"path": "C:/tmp/other.py", "line": 2, "severity": 2, "message": "careful", "source": "ruff"},
        ]
    )
    panel.show()
    qapp.processEvents()
    try:
        assert isinstance(panel.table.itemDelegate(), _ProblemsRowDelegate)
        viewport = panel.table.viewport()
        rest = viewport.grab().toImage()
        panel.table.selectRow(0)
        qapp.processEvents()
        selected = viewport.grab().toImage()
        assert not rest.isNull() and not selected.isNull()
        assert rest != selected
    finally:
        panel.close()


def test_problems_table_sorts_by_column(qapp):
    panel = ProblemsPanel()
    panel.set_problems(
        [
            {"path": "a.py", "line": 1, "severity": 1, "message": "zeta", "source": "x"},
            {"path": "b.py", "line": 2, "severity": 2, "message": "alpha", "source": "x"},
        ]
    )
    panel.table.sortItems(1, Qt.SortOrder.AscendingOrder)
    assert panel.table.item(0, 1).text() == "alpha"
    panel.close()
