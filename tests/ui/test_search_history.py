import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt
from aura.ui.widgets.search_panel import SearchPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _press_up(panel):
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier)
    return panel.eventFilter(panel.query_edit, event)


def _press_down(panel):
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
    return panel.eventFilter(panel.query_edit, event)


def test_search_history_up_down_navigation(qapp):
    panel = SearchPanel()
    panel._remember_search("alpha")
    panel._remember_search("beta")
    panel._remember_search("alpha")

    assert _press_up(panel) is True
    assert panel.query_edit.text() == "alpha"
    assert _press_up(panel) is True
    assert panel.query_edit.text() == "beta"
    assert _press_down(panel) is True
    assert panel.query_edit.text() == "alpha"
    assert len(panel._search_history) == 2
    panel.close()


def test_search_history_caps_at_twenty(qapp):
    panel = SearchPanel()
    for index in range(25):
        panel._remember_search(f"query{index}")
    assert len(panel._search_history) == 20
    assert panel._search_history[0] == "query5"
    panel.close()


def test_search_query_escape_clears(qapp):
    panel = SearchPanel()
    panel.query_edit.setText("needle")
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert panel.eventFilter(panel.query_edit, event) is True
    assert panel.query_edit.text() == ""
    panel.close()
