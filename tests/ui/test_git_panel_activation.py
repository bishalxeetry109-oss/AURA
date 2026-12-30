import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QTreeWidgetItem
from aura.ui.widgets.git_panel import ROLE_INDEX, GitPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_git_file_list_enter_opens_diff(qapp):
    from aura.ui.widgets.sidebar_3d import CompactRowDelegate

    panel = GitPanel()
    assert isinstance(panel.tree.itemDelegate(), CompactRowDelegate)
    assert isinstance(panel.history_tree.itemDelegate(), CompactRowDelegate)
    panel._unstaged_paths = ["a.txt"]
    item = QTreeWidgetItem(panel.tree)
    item.setData(0, ROLE_INDEX, "a.txt")
    seen: list[tuple[str, bool]] = []
    panel.open_diff_requested.connect(lambda path, staged: seen.append((path, staged)))
    panel.tree.itemActivated.emit(item, 0)
    assert seen == [("a.txt", False)]
    panel.close()
