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


def test_format_on_save_formats_and_saves(qapp, tmp_path: Path) -> None:
    target = tmp_path / "note.txt"
    target.write_text("hello   ", encoding="utf-8")
    tabs = EditorTabs()
    tabs._engine_mode = "native"
    editor = tabs.open_file(str(target))
    assert editor is not None
    tabs.set_format_on_save(True)
    assert tabs.save_editor(editor) is True
    assert target.read_text(encoding="utf-8") == "hello\n"
    tabs.close()


def test_format_on_save_off_keeps_text(qapp, tmp_path: Path) -> None:
    target = tmp_path / "note.txt"
    target.write_text("hello   ", encoding="utf-8")
    tabs = EditorTabs()
    tabs._engine_mode = "native"
    editor = tabs.open_file(str(target))
    assert editor is not None
    assert tabs.save_editor(editor) is True
    assert target.read_text(encoding="utf-8") == "hello   "
    tabs.close()


def test_settings_workspace_round_trips_format_on_save(qapp) -> None:
    from aura.core.config import AppConfig

    config = AppConfig()
    workspace = SettingsWorkspace(config)
    config.editor.format_on_save = True
    workspace.load_config(config)
    assert workspace.format_on_save.isChecked()
    config.editor.format_on_save = False
    workspace.load_config(config)
    workspace.format_on_save.setChecked(True)
    assert workspace.updated_config().editor.format_on_save is True
    workspace.close()
