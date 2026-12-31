import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.terminal_panel import TerminalPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_terminal_close_others_keeps_selected_tab(qapp):
    panel = TerminalPanel()
    panel.new_terminal(target=panel.tabs)
    assert panel.tabs.count() == 2
    panel._close_others_in(panel.tabs, 0)
    assert panel.tabs.count() == 1
    panel.kill_process()
    panel.close()
