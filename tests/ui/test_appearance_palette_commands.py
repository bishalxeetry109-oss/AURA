"""Palette commands for panel position and activity bar position."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_panel_and_activity_bar_palette_commands(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    palette = win._build_command_palette()
    by_id = {cid: cb for cid, _label, cb, _icon in palette._commands}
    for command_id in (
        "panel_pos_bottom",
        "panel_pos_right",
        "panel_pos_top",
        "activity_bar_left",
        "activity_bar_right",
        "activity_bar_hidden",
        "density_comfortable",
        "density_compact",
    ):
        assert command_id in by_id

    try:
        by_id["panel_pos_top"]()
        qapp.processEvents()
        assert app_state.config_service.config.sidebar.panel_position == "top"
        by_id["panel_pos_bottom"]()
        qapp.processEvents()
        assert app_state.config_service.config.sidebar.panel_position == "bottom"

        by_id["activity_bar_right"]()
        qapp.processEvents()
        assert app_state.config_service.config.sidebar.activity_bar_position == "right"
        by_id["activity_bar_left"]()
        qapp.processEvents()
        assert app_state.config_service.config.sidebar.activity_bar_position == "left"

        by_id["density_compact"]()
        qapp.processEvents()
        assert app_state.config_service.config.ui_density == "compact"
        by_id["density_comfortable"]()
        qapp.processEvents()
        assert app_state.config_service.config.ui_density == "comfortable"
    finally:
        app_state.config_service.config.sidebar.panel_position = "bottom"
        app_state.config_service.config.sidebar.activity_bar_position = "left"
        app_state.config_service.config.ui_density = "comfortable"
    win.close()
