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


def test_debug_console_clear_button(qapp):
    console = DebugConsole()
    assert not console.clear_button.isEnabled()
    console.log("one")
    console.log("two")
    assert "one" in console.output.toPlainText()
    assert console.clear_button.isEnabled()
    console.clear_button.click()
    assert console.output.toPlainText() == ""
    assert not console.clear_button.isEnabled()
    console.close()
