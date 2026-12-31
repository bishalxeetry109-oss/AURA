"""Premium 3D glass upgrade: SVG icon pack, motion, and depth QSS layer."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.motion import attach_hover_lift, stagger_fade
from aura.ui.theme.qss.glass import glass_qss
from aura.ui.theme.tokens import build_qss, tokens_for
from aura.ui.widgets.icon_pack import has_icon, icon_icon, icon_names, icon_pixmap


def test_icon_pack_ships_svg_assets_for_every_rail_surface() -> None:
    names = icon_names()
    for expected in ("nav_files", "nav_search", "nav_git", "nav_agent", "nav_settings"):
        assert expected in names
        assert has_icon(expected)


def test_icon_pack_renders_tinted_pixmap_and_icon(qapp) -> None:
    pixmap = icon_pixmap("nav_agent", "#4d6bff", size=22, glow=True)
    assert not pixmap.isNull()
    icon = icon_icon("nav_agent", "#4d6bff", size=22)
    assert not icon.isNull()
    assert icon_pixmap("missing_icon", "#ffffff").isNull()


def test_hover_lift_and_stagger_are_safe_without_widgets(qapp) -> None:
    from aura.ui.qt import QSize, QToolButton

    btn = QToolButton()
    filt = attach_hover_lift(btn, base=18, lift=3)
    assert filt is not None
    assert btn.iconSize() == QSize(18, 18)
    stagger_fade([], step=10, duration=100)


def test_depth_layer_rules_present_for_every_theme() -> None:
    for name in ("dark", "light", "cursor", "cyber", "aurora"):
        qss = glass_qss(name, tokens_for(name))
        assert "3D depth pass" in qss
        assert "QToolButton#railButton:pressed" in qss
        assert "QStatusBar QToolButton:hover" in qss
        full = build_qss(name)
        assert full.count("{") == full.count("}")
