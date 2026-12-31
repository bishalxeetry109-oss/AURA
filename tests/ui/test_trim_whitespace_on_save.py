from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.settings_workspace import SettingsWorkspace


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_trim_whitespace_on_save_cleans_file(qapp, tmp_path: Path) -> None:
    target = tmp_path / "note.txt"
    target.write_text("hello   \nworld\t\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs._engine_mode = "native"
    editor = tabs.open_file(str(target))
    assert editor is not None
    tabs.set_trim_whitespace_on_save(True)
    assert tabs.save_editor(editor) is True
    assert target.read_text(encoding="utf-8") == "hello\nworld\n"
    tabs.close()


def test_settings_round_trips_trim_whitespace_on_save(qapp) -> None:
    from aura.core.config import AppConfig

    config = AppConfig()
    workspace = SettingsWorkspace(config)
    config.editor.trim_whitespace_on_save = True
    workspace.load_config(config)
    assert workspace.trim_whitespace_on_save.isChecked()
    workspace.trim_whitespace_on_save.setChecked(False)
    assert workspace.updated_config().editor.trim_whitespace_on_save is False
    workspace.close()
