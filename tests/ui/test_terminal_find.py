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


def test_terminal_find_counts_and_navigates(qapp):
    widget = _TerminalSessionWidget()
    widget._append("first error here\nsecond error here\n")
    widget.toggle_find()
    assert widget.find_bar.isHidden() is False
    widget.find_edit.setText("error")
    assert widget.find_count_label.text() == "2 matches"
    widget.find_next()
    assert widget.output.textCursor().selectedText() == "error"
    widget.toggle_find()
    assert widget.find_bar.isHidden() is True
    widget.close()


def test_terminal_find_escape_closes_and_shift_enter_goes_back(qapp):
    from aura.ui.qt import QEvent, QKeyEvent, Qt

    widget = _TerminalSessionWidget()
    widget._append("first error\nsecond error\n")
    widget.toggle_find()
    widget.find_edit.setText("error")
    escape = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert widget.eventFilter(widget.find_edit, escape) is True
    assert widget.find_bar.isHidden() is True
    widget.toggle_find()
    widget.find_next()
    shift_enter = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Return,
        Qt.KeyboardModifier.ShiftModifier,
    )
    assert widget.eventFilter(widget.find_edit, shift_enter) is True
    widget.close()
