import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.settings_workspace import SettingsWorkspace


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_indent_guides_toggle_on_editor(qapp):
    editor = CodeEditor(None, engine="native")
    assert editor.shows_indent_guides() is True
    editor.set_indent_guides(False)
    assert editor.shows_indent_guides() is False
    editor.set_indent_guides(True)
    assert editor.shows_indent_guides() is True
    editor.close()


def test_settings_round_trips_indent_guides(qapp):
    config = AppConfig()
    workspace = SettingsWorkspace(config)
    config.editor.indent_guides = False
    workspace.load_config(config)
    assert workspace.indent_guides.isChecked() is False
    workspace.indent_guides.setChecked(True)
    assert workspace.updated_config().editor.indent_guides is True
    workspace.close()
