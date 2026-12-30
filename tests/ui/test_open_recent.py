from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_open_recent_lists_and_opens_workspace(qapp, tmp_path: Path):
    first = tmp_path / "project_one"
    second = tmp_path / "project_two"
    first.mkdir()
    second.mkdir()
    win = _window(tmp_path)
    win.state.config_service.add_recent_workspace(str(first))
    win.state.config_service.add_recent_workspace(str(second))
    win._rebuild_recent_menu()
    qapp.processEvents()
    entries = [a for a in win._open_recent_menu.actions() if not a.isSeparator()]
    assert entries and entries[0].toolTip() == str(second)
    assert second.name in entries[0].text()
    entries[0].trigger()
    qapp.processEvents()
    assert Path(win.state.workspace.root) == second.resolve()

    clear = [a for a in win._open_recent_menu.actions() if "Clear Recently Opened" in a.text()]
    assert clear
    clear[0].trigger()
    qapp.processEvents()
    assert win.state.config_service.config.recent_workspaces == []
    remaining = [a for a in win._open_recent_menu.actions() if not a.isSeparator()]
    assert remaining and "No recent workspaces" in remaining[0].text()
    assert not remaining[0].isEnabled()
    win.close()
