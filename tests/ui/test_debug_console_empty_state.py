import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.debug_console import DebugConsole


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_debug_console_empty_state_tracks_output(qapp):
    console = DebugConsole()
    console.resize(640, 320)
    console.show()
    qapp.processEvents()
    assert console.empty_state.isHidden() is False
    console.log("> x")
    qapp.processEvents()
    assert console.empty_state.isHidden() is True
    console.clear_output()
    qapp.processEvents()
    assert console.empty_state.isHidden() is False
    console.close()
