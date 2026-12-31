"""Palette toggles for Auto Save and Format On Save."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_auto_save_and_format_on_save_toggles(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    cfg = app_state.config_service.config
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    palette = win._build_command_palette()
    by_id = {cid: cb for cid, _label, cb, _icon in palette._commands}
    assert {"toggle_auto_save", "toggle_format_on_save"} <= set(by_id)

    start_auto = bool(cfg.editor.auto_save)
    start_format = bool(cfg.editor.format_on_save)
    try:
        by_id["toggle_auto_save"]()
        qapp.processEvents()
        assert bool(cfg.editor.auto_save) is (not start_auto)
        by_id["toggle_auto_save"]()
        assert bool(cfg.editor.auto_save) is start_auto

        by_id["toggle_format_on_save"]()
        qapp.processEvents()
        assert bool(cfg.editor.format_on_save) is (not start_format)
        by_id["toggle_format_on_save"]()
        assert bool(cfg.editor.format_on_save) is start_format
    finally:
        cfg.editor.auto_save = start_auto
        cfg.editor.format_on_save = start_format
    win.close()
