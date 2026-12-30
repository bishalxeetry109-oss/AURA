"""Status bar visibility toggle."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig


def test_status_bar_visibility_default() -> None:
    assert AppConfig().sidebar.status_bar_visible is True


def test_status_bar_toggle_updates_action_and_config(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    assert win.statusBar().isVisible()
    assert win._status_bar_action.isChecked()

    win._apply_status_bar_visibility(False, announce=True)
    qapp.processEvents()
    assert not win.statusBar().isVisible()
    assert app_state.config_service.config.sidebar.status_bar_visible is False
    assert not win._status_bar_action.isChecked()

    win._apply_status_bar_visibility(True, announce=True)
    qapp.processEvents()
    assert win.statusBar().isVisible()
    assert app_state.config_service.config.sidebar.status_bar_visible is True
    assert win._status_bar_action.isChecked()
    win.close()


def test_transient_message_replaces_left_status_cluster(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.statusBar().clearMessage()
    qapp.processEvents()
    assert win.branch_label.isVisible()
    win.statusBar().showMessage("Provider unreachable", 3000)
    qapp.processEvents()
    assert not win.branch_label.isVisible()
    assert not win.problems_label.isVisible()
    win.statusBar().clearMessage()
    qapp.processEvents()
    assert win.branch_label.isVisible()
    win.close()
