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


def test_minimap_toggle_on_editor(qapp):
    editor = CodeEditor("demo.py", engine="native")
    editor.set_minimap_visible(False)
    assert editor.minimap_is_visible() is False
    editor.set_minimap_visible(True)
    assert editor.minimap_is_visible() is True
    editor.close()


def test_settings_round_trips_minimap(qapp):
    config = AppConfig()
    workspace = SettingsWorkspace(config)
    config.editor.minimap = False
    workspace.load_config(config)
    assert workspace.minimap.isChecked() is False
    workspace.minimap.setChecked(True)
    assert workspace.updated_config().editor.minimap is True
    workspace.close()
