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


def test_bracket_colorization_toggle_on_editor(qapp):
    editor = CodeEditor("demo.py", engine="native")
    assert editor.bracket_colorization_enabled() is True
    editor.set_bracket_colorization(False)
    assert editor.bracket_colorization_enabled() is False
    editor.close()


def test_settings_round_trips_bracket_colorization(qapp):
    config = AppConfig()
    workspace = SettingsWorkspace(config)
    config.editor.bracket_colorization = False
    workspace.load_config(config)
    assert workspace.bracket_colorization.isChecked() is False
    workspace.bracket_colorization.setChecked(True)
    assert workspace.updated_config().editor.bracket_colorization is True
    workspace.close()
