"""Design contract: the premium 3D chrome stays wired into the shell."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.command_capsule import CommandCapsule
from aura.ui.widgets.editor_toolbar import EditorToolbar
from aura.ui.widgets.living_chrome import ChromePointerLight, ChromeSweep
from aura.ui.widgets.panel_tab_bar import PanelTabBar


def test_qss_carries_the_3d_surface_markers() -> None:
    qss = build_qss("aurora")
    for marker in (
        "QToolButton#commandCenter",
        "QToolButton#editorToolButton:hover",
        "QToolButton#kali-win-btn",
        "QFrame#settingsPage QComboBox",
        "QDialog#modelDialog QComboBox",
        "QToolButton#breadcrumbSegment",
        "QToolButton#breadcrumbSymbol",
    ):
        assert marker in qss, marker
    assert qss.count("{") == qss.count("}")


def test_shell_wires_the_premium_3d_components(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        win.show()
        qapp.processEvents()
        assert isinstance(win.command_center, CommandCapsule)
        assert isinstance(win.editor_toolbar, EditorToolbar)
        assert win.editor_toolbar.beacon() is not None
        assert isinstance(win._panel_tabs.tabBar(), PanelTabBar)
        assert isinstance(win.chrome_sweep, ChromeSweep)
        assert win.findChildren(ChromePointerLight), "chrome pointer light missing"
        assert win.command_center._tokens.get("accent") == win._tokens.get("accent")
    finally:
        win.close()
