import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.outline_view import OutlineView


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_outline_rows_paint_as_glass_slabs(qapp):
    from aura.ui.widgets.outline_view import _OutlineItemDelegate

    outline = OutlineView()
    outline.resize(360, 300)
    outline.set_symbols(
        [
            ("function", "run_task", 10, "def run_task()"),
            ("class", "Runner", 20, "class Runner"),
        ]
    )
    outline.show()
    qapp.processEvents()
    try:
        assert isinstance(outline.list.itemDelegate(), _OutlineItemDelegate)
        rest = outline.list.viewport().grab().toImage()
        outline.list.setCurrentRow(0)
        qapp.processEvents()
        selected = outline.list.viewport().grab().toImage()
        assert not rest.isNull() and not selected.isNull()
        assert rest != selected
    finally:
        outline.close()


def test_outline_filter_narrows_symbols_and_updates_count(qapp):
    outline = OutlineView()
    outline.set_symbols(
        [
            ("function", "run_task", 10, "def run_task()"),
            ("class", "Runner", 20, "class Runner"),
            ("method", "stop", 30, "def stop(self)"),
        ]
    )
    assert outline.list.count() == 3
    assert outline.count_label.text() == "3"

    outline.filter_edit.setText("run")
    assert outline.list.count() == 2
    assert outline.count_label.text() == "2/3"

    outline.filter_edit.setText("stop")
    assert outline.list.count() == 1
    outline.filter_edit.clear()
    assert outline.list.count() == 3

    outline.highlight_line(25)
    assert outline.list.currentRow() == 1
    outline.close()
