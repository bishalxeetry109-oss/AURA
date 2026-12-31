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


def test_debug_console_history_navigation(qapp) -> None:
    console = DebugConsole()
    seen: list[str] = []
    console.evaluate_requested.connect(seen.append)
    for expression in ("x + 1", "len(items)"):
        console.input.setText(expression)
        console.input.returnPressed.emit()
    assert seen == ["x + 1", "len(items)"]
    console._history_step(-1)
    assert console.input.text() == "len(items)"
    console._history_step(-1)
    assert console.input.text() == "x + 1"
    console._history_step(1)
    assert console.input.text() == "len(items)"
    console._history_step(1)
    assert console.input.text() == ""
    console.close()
