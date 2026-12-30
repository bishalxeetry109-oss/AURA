"""Settings → Reset to defaults (appearance/layout/editor prefs only)."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_reset_to_defaults_preserves_ai_settings(qapp) -> None:
    from aura.core.config import AppConfig
    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    cfg = AppConfig()
    cfg.theme = "aurora"
    cfg.glass_effects = False
    cfg.ui_density = "compact"
    cfg.sidebar.position = "right"
    cfg.sidebar.activity_bar_position = "hidden"
    cfg.editor.font_size = 18
    cfg.ai.provider = "openai"
    cfg.ai.api_key = "sk-keep-me"
    cfg.recent_workspaces = ["C:/project"]
    workspace = SettingsWorkspace(cfg)
    workspace.show()
    qapp.processEvents()
    workspace._reset_appearance_defaults()
    qapp.processEvents()
    updated = workspace.updated_config()
    default = AppConfig()
    assert updated.theme == default.theme
    assert updated.glass_effects is True
    assert updated.ui_density == "comfortable"
    assert updated.sidebar.position == "left"
    assert updated.sidebar.activity_bar_position == "left"
    assert updated.editor.font_size == default.editor.font_size
    assert updated.ai.provider == "openai"
    assert updated.ai.api_key == "sk-keep-me"
    assert updated.recent_workspaces == ["C:/project"]
    workspace.close()
