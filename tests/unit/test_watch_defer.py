"""Workspace watch events defer LSP sync while an agent turn is running."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QObject
from aura.ui.widgets.main_window_workspace import MainWindowWorkspaceMixin


class _WorkspaceStub:
    def __init__(self) -> None:
        self.synced: list[list[str]] = []

    def sync_lsp_files(self, paths: list) -> None:
        self.synced.append(list(paths))


class _Window(MainWindowWorkspaceMixin, QObject):
    def __init__(self) -> None:
        super().__init__()
        self.workspace_service = _WorkspaceStub()
        self.busy = False

    def _agent_busy(self) -> bool:
        return self.busy


def test_watch_events_defer_while_agent_is_busy() -> None:
    _app = QApplication.instance() or QApplication([])
    window = _Window()
    window.busy = True
    window._on_workspace_files_changed(["a.py"])
    window._on_workspace_files_changed(["b.py"])
    assert window.workspace_service.synced == []
    assert window._deferred_watch_paths == ["a.py", "b.py"]

    window.busy = False
    window._flush_deferred_watch_paths()
    assert window.workspace_service.synced == [["a.py", "b.py"]]
    assert window._deferred_watch_paths == []
    timer = window._deferred_watch_timer
    if timer is not None:
        timer.stop()
    window.deleteLater()


def test_watch_events_sync_immediately_when_idle() -> None:
    _app = QApplication.instance() or QApplication([])
    window = _Window()
    window._on_workspace_files_changed(["c.py"])
    assert window.workspace_service.synced == [["c.py"]]
    window.deleteLater()
