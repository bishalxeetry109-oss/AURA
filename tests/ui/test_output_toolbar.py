import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QPlainTextEdit
from aura.ui.widgets.output_panel import OutputPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_output_channels_and_filter(qapp):
    panel = OutputPanel()
    panel.log("first line", "Output")
    panel.log("error: boom", "Output")
    panel.log("channel line", "Automation")
    panel.tabs.setCurrentIndex(0)
    panel.filter_edit.setText("boom")
    qapp.processEvents()
    assert panel.output.toPlainText() == "error: boom"
    panel.filter_edit.setText("")
    qapp.processEvents()
    assert "first line" in panel.output.toPlainText()
    assert "error: boom" in panel.output.toPlainText()
    panel.close()


def test_output_copy_clear_and_wrap(qapp):
    panel = OutputPanel()
    panel.log("hello", "Output")
    panel._copy_current()
    assert QApplication.clipboard().text() == "hello"
    panel._clear_current()
    assert panel.output.toPlainText() == ""
    assert "Output" in panel._channel_lines and panel._channel_lines["Output"] == []
    panel.wrap_button.setChecked(True)
    panel._toggle_wrap()
    assert panel.output.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
    panel.wrap_button.setChecked(False)
    panel._toggle_wrap()
    assert panel.output.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap
    panel.close()


def test_output_escape_clears_filter(qapp):
    from aura.ui.qt import QEvent, QKeyEvent, Qt

    panel = OutputPanel()
    panel.log("first line", "Output")
    panel.log("error: boom", "Output")
    panel.tabs.setCurrentIndex(0)
    panel.filter_edit.setText("boom")
    qapp.processEvents()
    assert panel.output.toPlainText() == "error: boom"
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert panel.eventFilter(panel.filter_edit, event) is True
    qapp.processEvents()
    assert panel.filter_edit.text() == ""
    assert "first line" in panel.output.toPlainText()
    panel.close()
