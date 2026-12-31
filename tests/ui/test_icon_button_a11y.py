"""Every icon-only control in the shell must expose an accessible name."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QAbstractButton
from aura.ui.widgets.send_orb import DepthSendButton


def test_send_orb_names_itself(qapp) -> None:
    button = DepthSendButton()
    try:
        assert button.accessibleName() == "Send message"
        assert button.accessibleDescription()
    finally:
        button.close()


def test_shell_has_no_unnamed_icon_buttons(qapp, tmp_path: Path) -> None:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    window = MainWindow(state)
    window.resize(1400, 860)
    window.show()
    qapp.processEvents()
    try:
        unnamed = [
            (button.objectName(), type(button).__name__)
            for button in window.findChildren(QAbstractButton)
            if button.isVisible()
            and not (button.text() or "").strip()
            and not (button.accessibleName() or "").strip()
        ]
        assert unnamed == [], f"icon-only controls need an accessible name: {unnamed}"
    finally:
        window.close()
