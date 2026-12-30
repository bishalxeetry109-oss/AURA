"""Accessibility and header-consolidation guardrails for the shell."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.main_window import MainWindow
from aura.ui.qt import Qt, QToolButton
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.session_history import SessionHistoryPage
from aura.ui.widgets.settings_workspace import SettingsWorkspace


def _window(app_state) -> MainWindow:
    window = MainWindow(app_state)
    window.show()
    return window


def test_status_bar_controls_have_button_semantics(qapp, app_state) -> None:
    win = _window(app_state)
    for name in (
        "lang_label",
        "problems_label",
        "indent_label",
        "encoding_label",
        "eol_label",
        "health_chip",
        "branch_label",
        "privacy_label",
    ):
        control = getattr(win, name)
        assert isinstance(control, QToolButton), f"{name} must be a focusable button"
        assert control.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert control.accessibleName(), f"{name} needs an accessible name"
    win.close()


def test_agent_header_is_lean_and_accessible(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    for name in (
        "sidebar_toggle",
        "plan_toggle",
        "header_new_btn",
        "expand_btn",
        "hide_dock_btn",
    ):
        button = getattr(panel, name)
        assert button.accessibleName(), f"{name} needs an accessible name"
    assert not hasattr(panel, "strip_help_btn")
    assert not hasattr(panel, "strip_context_btn")
    panel.close()

def test_settings_and_history_share_the_page_header(qapp) -> None:
    settings = SettingsWorkspace(AppConfig())
    history = SessionHistoryPage()
    assert settings.page_header.objectName() == "pageHeader"
    assert history.page_header.objectName() == "pageHeader"
    assert settings.page_header.title_label.text() == "Settings"
    assert history.page_header.title_label.text() == "Saved Chat Sessions"
    assert settings.navigation.width() == 200
    settings.close()
    history.close()
