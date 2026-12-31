"""Unfocused split editor groups get a gentle depth veil."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.editor_tabs import EditorTabs


def test_group_veil_sets_and_clears_the_scrim(qapp) -> None:
    tabs = EditorTabs()
    try:
        tabs.set_motion_enabled(False)
        assert tabs.group_veil() == 0.0
        tabs.set_group_veil(True)
        assert tabs.group_veil() == pytest.approx(0.06)
        assert tabs._focus_scrim._dim == pytest.approx(0.06)
        tabs.set_group_veil(False)
        assert tabs.group_veil() == 0.0
        assert tabs._focus_scrim._dim == pytest.approx(0.0)
    finally:
        tabs.close()


def test_group_veil_and_zen_veil_combine(qapp) -> None:
    tabs = EditorTabs()
    try:
        tabs.set_motion_enabled(False)
        tabs.set_group_veil(True)
        tabs.set_zen_focus(False, True)
        assert tabs._focus_scrim._dim == pytest.approx(0.30)
        tabs.set_zen_focus(True)
        assert tabs._focus_scrim._dim == pytest.approx(0.06)
    finally:
        tabs.close()


def test_split_groups_veil_the_inactive_pane(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    app_state.config_service.config.reduce_motion = True
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    try:
        win.editor_tabs_b.show()
        qapp.processEvents()
        win.editor_tabs.set_motion_enabled(False)
        win.editor_tabs_b.set_motion_enabled(False)
        win._mark_active_editor_group()
        assert win.editor_tabs_b.group_veil() == pytest.approx(0.06)
        assert win.editor_tabs.group_veil() == pytest.approx(0.0)

        win.editor_tabs_b.hide()
        win._mark_active_editor_group()
        assert win.editor_tabs_b.group_veil() == pytest.approx(0.0)
    finally:
        win.close()
