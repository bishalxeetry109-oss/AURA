import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.qt import QApplication
from aura.ui.widgets.settings_workspace import SettingsWorkspace
from aura.ui.widgets.terminal_panel import TerminalPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_custom_profiles_listed_first(qapp):
    panel = TerminalPanel()
    panel.set_preferences(
        "",
        "Consolas",
        10,
        profiles=[{"name": "My Shell", "command": "python"}],
    )
    profiles = panel.available_profiles()
    assert profiles[0] == ("My Shell", "python")
    labels = [menu.actions()[0].text() for menu, _owner in panel._profile_menus]
    assert "My Shell" in labels
    panel.close()


def test_settings_round_trips_terminal_profiles(qapp):
    config = AppConfig()
    workspace = SettingsWorkspace(config)
    workspace.terminal_profiles.setText("Git Bash=bash.exe; Python=python")
    updated = workspace.updated_config()
    names = [entry["name"] for entry in updated.terminal.profiles]
    assert names == ["Git Bash", "Python"]
    workspace.load_config(updated)
    assert "Git Bash=bash.exe" in workspace.terminal_profiles.text()
    workspace.close()
