import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.terminal_panel import _TerminalSessionWidget


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_terminal_empty_state_hides_once_output_arrives(qapp):
    widget = _TerminalSessionWidget()
    widget.resize(640, 320)
    widget.show()
    qapp.processEvents()
    assert widget.empty_state.isHidden() is False
    assert widget.empty_state.title.text() == "Terminal ready"
    widget._append("[cwd] C:\\work\n")
    qapp.processEvents()
    assert widget.empty_state.isHidden() is False
    widget._append("hello from the shell\n")
    qapp.processEvents()
    assert widget.empty_state.isHidden() is True
    widget.close()
