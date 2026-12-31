"""Bottom panel tabs paint as recessed glass keys."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.panel_tab_bar import PanelTabBar


def _bar() -> PanelTabBar:
    bar = PanelTabBar()
    for label in ("Problems", "Output", "Terminal"):
        bar.addTab(label)
    bar.resize(420, 34)
    bar.setCurrentIndex(0)
    return bar


def test_panel_tab_bar_paints_inactive_slabs(qapp) -> None:
    bar = _bar()
    try:
        bar.show()
        qapp.processEvents()
        image = bar.grab().toImage()
        assert not image.isNull()
        # Inactive tabs sit in the same row and are painted.
        assert bar.tabRect(1).width() > 16
    finally:
        bar.close()


def test_panel_tab_bar_hover_lifts_a_tab(qapp) -> None:
    bar = _bar()
    try:
        bar.show()
        qapp.processEvents()
        rest = bar.grab().toImage()
        bar._hover_index = 1
        bar.update()
        qapp.processEvents()
        hovered = bar.grab().toImage()
        assert rest != hovered
        assert bar.hover_index() == 1
    finally:
        bar.close()


def test_main_window_panel_uses_the_slab_tab_bar(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        assert isinstance(win._panel_tabs.tabBar(), PanelTabBar)
    finally:
        win.close()
