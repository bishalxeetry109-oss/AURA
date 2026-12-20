"""Shared Qt fixture.

One QApplication lives for the whole session, and its widgets are deleted while
the application is still alive. Without this, Qt sometimes crashes when Python
destroys widgets after the application is gone.
"""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401

    HAS_QT = True
except Exception:
    HAS_QT = False


@pytest.fixture(scope="session")
def qapp():
    if not HAS_QT:
        pytest.skip("No Qt binding available")
    from aura.ui.qt import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    app.processEvents()


@pytest.fixture()
def app_state(tmp_path):
    """AppState wired to a throwaway workspace and SQLite store for UI tests."""
    from aura.core.state import AppState
    from aura.core.workspace import WorkspaceManager
    from aura.storage.db import Storage

    state = AppState(storage=Storage(tmp_path / "state.db"))
    # Keep config writes (e.g. persisted composer toggles) out of the real
    # user config directory.
    state.config_service.path = tmp_path / "config.json"
    workspace = WorkspaceManager()
    workspace.open(tmp_path)
    state.workspace = workspace
    return state
