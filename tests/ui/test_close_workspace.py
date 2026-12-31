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


def test_close_workspace_clears_roots_and_views(qapp, tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "app.py").write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    win.open_workspace(str(ws))
    qapp.processEvents()
    assert win.state.workspace.roots
    win.editor_tabs.open_file(str(ws / "app.py"))
    qapp.processEvents()

    win._close_workspace()
    qapp.processEvents()
    assert win.state.workspace.roots == []
    assert win.explorer._root == ""
    assert win.explorer._roots == []
    assert win.explorer.folder_strip.isHidden()
    assert win.search_panel._roots == []
    assert win.editor_tabs.count() == 0
    assert "No project" in win.project_label.text()
    win.close()
