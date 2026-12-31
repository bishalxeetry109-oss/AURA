from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication
from aura.ui.widgets.keybindings_editor import KeybindingsDialog


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_dialog_filters_and_rebinds(qapp):
    entries = [
        ("save", "Save", "Ctrl+S"),
        ("open_file", "Open File", "Ctrl+O"),
        ("save_all", "Save All", ""),
    ]
    from aura.ui.widgets.sidebar_3d import CompactRowDelegate

    dialog = KeybindingsDialog(entries)
    assert isinstance(dialog.tree.itemDelegate(), CompactRowDelegate)
    assert dialog.tree.topLevelItemCount() == 3
    dialog.search_edit.setText("save")
    qapp.processEvents()
    assert dialog.tree.topLevelItemCount() == 2
    dialog.search_edit.setText("")
    qapp.processEvents()

    changes = []
    dialog.shortcut_changed.connect(lambda cid, seq: changes.append((cid, seq)))
    dialog.apply_shortcut("save_all", "Ctrl+Shift+Alt+S")
    assert dialog.shortcut_for("save_all") == "Ctrl+Shift+Alt+S"
    assert changes[-1] == ("save_all", "Ctrl+Shift+Alt+S")

    # Rebinding onto an existing chord clears the old command's binding.
    dialog.apply_shortcut("open_file", "Ctrl+S")
    assert dialog.shortcut_for("open_file") == "Ctrl+S"
    assert dialog.shortcut_for("save") == ""
    assert changes[-1] == ("open_file", "Ctrl+S")
    dialog.close()


def test_capture_edit_records_sequence(qapp):
    dialog = KeybindingsDialog([("save", "Save", "Ctrl+S")])
    dialog._on_item_double_clicked(dialog.tree.topLevelItem(0), 0)
    assert not dialog.capture_edit.isHidden()
    dialog.capture_edit.setText("Ctrl+Alt+K")
    dialog._commit_capture()
    assert dialog.shortcut_for("save") == "Ctrl+Alt+K"
    assert dialog.capture_edit.isHidden()
    dialog.close()


def test_main_window_rebinding_persists(qapp, tmp_path: Path):
    win = _window(tmp_path)
    actions = win._keybinding_actions()
    assert "save" in actions
    win._set_keybinding("save", "Ctrl+Alt+Shift+K")
    qapp.processEvents()
    assert actions["save"][1].shortcut().toString() == "Ctrl+Alt+Shift+K"
    assert win.state.config_service.config.keybindings["save"] == "Ctrl+Alt+Shift+K"
    saved = win.state.config_service.path.read_text(encoding="utf-8")
    assert "Ctrl+Alt+Shift+K" in saved
    win._set_keybinding("save", "")
    assert "save" not in win.state.config_service.config.keybindings
    win.close()
