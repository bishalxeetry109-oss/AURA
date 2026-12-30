import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.settings_workspace import SettingsWorkspace


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_auto_closing_brackets_toggle(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("")
    editor.editor.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_ParenLeft, Qt.KeyboardModifier.NoModifier, "(")
    )
    assert editor.text() == "()"

    editor.set_auto_closing_brackets(False)
    editor.set_text("")
    editor.editor.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_ParenLeft, Qt.KeyboardModifier.NoModifier, "(")
    )
    assert editor.text() == "("
    editor.close()


def test_settings_round_trips_auto_closing_brackets(qapp):
    config = AppConfig()
    workspace = SettingsWorkspace(config)
    config.editor.auto_closing_brackets = False
    workspace.load_config(config)
    assert workspace.auto_closing_brackets.isChecked() is False
    workspace.auto_closing_brackets.setChecked(True)
    assert workspace.updated_config().editor.auto_closing_brackets is True
    workspace.close()
