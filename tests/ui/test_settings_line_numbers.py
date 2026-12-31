"""Settings UI exposes the persisted Show line numbers preference."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_settings_line_numbers_checkbox(qapp) -> None:
    from aura.core.config import AppConfig
    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    cfg = AppConfig()
    ws = SettingsWorkspace(cfg)
    cfg.editor.line_numbers = False
    ws.load_config(cfg)
    assert ws.line_numbers.isChecked() is False
    ws.line_numbers.setChecked(True)
    assert ws.updated_config().editor.line_numbers is True
    ws.close()
