"""Shared Qt fixture.

One QApplication lives for the whole session, and its widgets are deleted while
the application is still alive. Without this, Qt sometimes crashes when Python
destroys widgets after the application is gone.
"""
from __future__ import annotations

import os
import tempfile

import pytest

# Keep background indexing workers off the user's real data directory during
# tests; sharing that SQLite store can leave a pool worker waiting on locks
# after the Qt widget that started it has already closed.
os.environ.setdefault("AURA_DATA_DIR", tempfile.mkdtemp(prefix="aura-test-data-"))

try:
    import PySide6  # noqa: F401

    HAS_QT = True
except Exception:
    HAS_QT = False


@pytest.fixture(autouse=True)
def _clear_ollama_runtime_caches():
    """Each test starts with empty process-wide Ollama TTL caches."""
    try:
        from aura.integrations.ollama_runtime import clear_runtime_caches

        clear_runtime_caches()
    except Exception:
        pass
    yield


@pytest.fixture(scope="session")
def qapp():
    if not HAS_QT:
        pytest.skip("No Qt binding available")
    from aura.ui.qt import QApplication
    from aura.ui.theme.tokens import load_fonts

    app = QApplication.instance() or QApplication([])
    load_fonts()
    yield app
    for widget in list(app.topLevelWidgets()):
        widget.close()
        widget.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    try:
        from PySide6.QtCore import QThreadPool

        pool = QThreadPool.globalInstance()
        pool.clear()
        pool.waitForDone(10000)
        app.processEvents()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _discard_top_level_widgets():
    yield
    if not HAS_QT:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    for widget in list(app.topLevelWidgets()):
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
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
