import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QTreeWidgetItem
from aura.ui.widgets.search_panel import SearchPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_search_results_collapse_and_expand_all(qapp):
    panel = SearchPanel()
    group = QTreeWidgetItem(panel.results, ["file.py"])
    QTreeWidgetItem(group, ["1   match"])
    group.setExpanded(True)

    panel.collapse_all_button.click()
    assert group.isExpanded() is False
    panel.expand_all_button.click()
    assert group.isExpanded() is True
    panel.close()
