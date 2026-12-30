"""Regression coverage for the Aurora Glass main-window chrome."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.main_window import MainWindow
from aura.ui.qt import QPoint


@pytest.fixture()
def window(qapp, app_state):
    win = MainWindow(app_state)
    win.resize(1440, 900)
    win.show()
    qapp.processEvents()
    yield win
    for group in (
        getattr(win, "editor_tabs", None),
        getattr(win, "editor_tabs_b", None),
        getattr(win, "editor_tabs_c", None),
        getattr(win, "editor_tabs_d", None),
    ):
        if group is not None:
            group.close_all(force=True)
    win.close()


def test_titlebar_window_controls_catch_the_pointer_light(window) -> None:
    from aura.ui.widgets.living_chrome import ChromePointerLight

    light = window.titlebar.findChild(ChromePointerLight)
    assert light is not None
    assert light.parentWidget() is window.titlebar


def test_status_bar_catches_the_pointer_light(window) -> None:
    from aura.ui.widgets.living_chrome import ChromePointerLight

    light = window.statusBar().findChild(ChromePointerLight)
    assert light is not None
    assert light.parentWidget() is window.statusBar()


def test_activity_rail_and_editor_toolbar_catch_pointer_light(window) -> None:
    from aura.ui.widgets.living_chrome import ChromePointerLight

    for host in (window.nav_rail, window.editor_toolbar):
        light = host.findChild(ChromePointerLight)
        assert light is not None
        assert light.parentWidget() is host


def test_command_center_is_centered_in_the_menu_bar(window) -> None:
    cc = window.command_center
    assert cc.parentWidget() is window.menuBar()
    pos = cc.mapTo(window, cc.rect().topLeft())
    center = pos.x() + cc.width() / 2
    assert abs(center - window.width() / 2) <= 2
    assert pos.y() + cc.height() <= window.menuBar().height() + 4
    assert not window._command_keycap.isHidden()


def test_titlebar_layout_toggles_drive_docks(window, qapp) -> None:
    assert window._title_sidebar_btn.isChecked() == window.explorer_dock.isVisible()
    assert window._title_panel_btn.isChecked() == window.terminal_dock.isVisible()
    assert window._title_agent_btn.isChecked() == window.chat_dock.isVisible()

    window._title_panel_btn.click()
    qapp.processEvents()
    assert window.terminal_dock.isVisible()
    assert window._title_panel_btn.isChecked()

    window._title_sidebar_btn.click()
    qapp.processEvents()
    assert not window.explorer_dock.isVisible()
    assert not window._title_sidebar_btn.isChecked()


def test_layout_presets_show_and_hide_surfaces(window, qapp) -> None:
    window._apply_layout_preset("editor")
    qapp.processEvents()
    assert not window.explorer_dock.isVisible()
    assert not window.chat_dock.isVisible()
    assert not window.terminal_dock.isVisible()

    window._apply_layout_preset("terminal")
    qapp.processEvents()
    assert window.terminal_dock.isVisible()
    assert not window.explorer_dock.isVisible()

    window._apply_layout_preset("review")
    qapp.processEvents()
    assert window.explorer_dock.isVisible()
    assert window.chat_dock.isVisible()
    assert window.explorer_panel.current_tab() == "git"

    window._apply_layout_preset("default")
    qapp.processEvents()
    assert window.explorer_dock.isVisible()
    assert window.chat_dock.isVisible()


def test_title_chip_and_window_controls(window) -> None:
    window._set_title_project("my-project")
    assert window.title_project_chip.text() == "my-project"
    window._set_title_project("")
    assert window.title_project_chip.text() == "No folder"
    for button in (window.btn_min, window.btn_max, window.btn_close):
        assert not button.icon().isNull()


def test_chrome_is_draggable_and_content_is_not(window) -> None:
    assert window._titlebar_hit(QPoint(260, 10))
    assert not window._titlebar_hit(QPoint(window.width() // 2, window.height() // 2))
