import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QTextCursor
from aura.ui.widgets.terminal_panel import TerminalPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _point_on_url(session, needle: str):
    text = session.output.toPlainText()
    index = text.index(needle) + 2
    cursor = QTextCursor(session.output.document())
    cursor.setPosition(index)
    rect = session.output.cursorRect(cursor)
    return rect.center()


def test_url_at_output_position_finds_url(qapp):
    panel = TerminalPanel()
    session = panel.tabs.widget(0)
    session.output.setPlainText("See https://example.com/docs for details")
    session.resize(500, 200)
    session.show()
    qapp.processEvents()
    pos = _point_on_url(session, "https://example.com/docs")
    assert session.url_at_output_position(pos) == "https://example.com/docs"
    end_cursor = QTextCursor(session.output.document())
    end_cursor.movePosition(QTextCursor.MoveOperation.End)
    assert session.url_at_output_position(session.output.cursorRect(end_cursor).center()) is None
    panel.close()


def test_url_at_output_position_ignores_plain_text(qapp):
    panel = TerminalPanel()
    session = panel.tabs.widget(0)
    session.output.setPlainText("no links here")
    session.show()
    qapp.processEvents()
    cursor = QTextCursor(session.output.document())
    cursor.setPosition(3)
    pos = session.output.cursorRect(cursor).center()
    assert session.url_at_output_position(pos) is None
    panel.close()
