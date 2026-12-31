import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt
from aura.ui.widgets.preview_panel import PreviewPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_preview_url_controls_and_escape(qapp):
    panel = PreviewPanel()
    try:
        assert panel.open_button.isEnabled() is False
        panel.url_edit.setText("localhost:3000")
        assert panel.open_button.isEnabled() is True
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        assert panel.eventFilter(panel.url_edit, event) is True
        assert panel.url_edit.text() == ""
        assert panel.open_button.isEnabled() is False
        panel._switch_mode(1)
        assert panel.stack.currentIndex() == 1
    finally:
        panel.close()
