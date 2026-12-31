import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt
from aura.ui.widgets.terminal_panel import _TerminalSessionWidget


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _press(widget, key, text=""):
    event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text)
    return widget.eventFilter(widget.input, event)


def test_terminal_up_down_command_history(qapp):
    widget = _TerminalSessionWidget()
    widget._commands.extend(["echo one", "echo two"])
    widget.input.setText("")
    assert _press(widget, Qt.Key.Key_Up) is True
    assert widget.input.text() == "echo two"
    assert _press(widget, Qt.Key.Key_Up) is True
    assert widget.input.text() == "echo one"
    assert _press(widget, Qt.Key.Key_Down) is True
    assert widget.input.text() == "echo two"
    widget.close()


def test_terminal_history_menu_recalls_and_clears(qapp):
    widget = _TerminalSessionWidget()
    widget._commands.extend(["echo one", "echo two"])
    widget._populate_history_menu()
    labels = [action.text() for action in widget.history_menu.actions() if action.isEnabled()]
    assert "echo one" in labels and "echo two" in labels
    recall = next(action for action in widget.history_menu.actions() if action.text() == "echo one")
    recall.trigger()
    assert widget.input.text() == "echo one"
    clear = next(action for action in widget.history_menu.actions() if action.text() == "Clear history")
    clear.trigger()
    assert widget._commands == []
    widget.close()


def test_terminal_history_clear_hides_supervisor_entries(qapp, monkeypatch):
    widget = _TerminalSessionWidget()
    monkeypatch.setattr(
        widget,
        "command_history",
        lambda limit=50: [{"command": "git status"}],
    )
    widget._populate_history_menu()
    assert "git status" in [action.text() for action in widget.history_menu.actions()]
    widget._clear_history()
    widget._populate_history_menu()
    labels = [action.text() for action in widget.history_menu.actions()]
    assert "git status" not in labels
    assert "No commands yet" in labels
    widget.close()
