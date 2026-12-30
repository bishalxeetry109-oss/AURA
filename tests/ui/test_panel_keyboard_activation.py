import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QTreeWidgetItem
from aura.ui.widgets.outline_view import OutlineView
from aura.ui.widgets.search_panel import SearchPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_search_result_enter_opens_file(qapp):
    panel = SearchPanel()
    seen: list[tuple[str, int]] = []
    panel.file_open_requested.connect(lambda path, line: seen.append((path, line)))
    group = QTreeWidgetItem(panel.results, ["file.py"])
    child = QTreeWidgetItem(group, ["5   match"])
    child.setData(0, 256, "C:/tmp/file.py")
    child.setData(1, 256, 5)
    panel.results.itemActivated.emit(child, 0)
    assert seen == [("C:/tmp/file.py", 5)]
    panel.close()


def test_outline_enter_activates_symbol(qapp):
    outline = OutlineView()
    seen: list[int] = []
    outline.symbol_activated.connect(seen.append)
    outline.set_symbols([("function", "run", 12, "def run()")])
    outline.list.itemActivated.emit(outline.list.item(0))
    assert seen == [12]
    outline.close()
