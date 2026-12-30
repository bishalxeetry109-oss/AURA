"""Stage 11: the workbench visual-language layer is applied to every theme."""
from __future__ import annotations

from aura.ui.theme.palettes import DARK, LIGHT, PALETTES, with_accent
from aura.ui.theme.qss.base import build_qss
from aura.ui.theme.qss.workbench import workbench_qss


def test_workbench_layer_is_appended_to_the_stylesheet() -> None:
    sheet = build_qss("dark", glass=True)
    assert "/* KALI Workbench" in sheet
    assert "#panelToolbar" in sheet
    assert "QDockWidget::title" in sheet
    assert "#editorTabs QTabBar::tab:selected" in sheet
    assert "QStatusBar QToolButton#notificationButton" in sheet


def test_workbench_layer_covers_every_theme() -> None:
    for name in PALETTES:
        sheet = build_qss(name, glass=False)
        assert "/* KALI Workbench" in sheet, name


def test_workbench_layer_uses_theme_tokens_not_literal_text_colours() -> None:
    for tokens, name in ((DARK, "dark"), (LIGHT, "light")):
        layer = workbench_qss(name, dict(with_accent(tokens, "")))
        assert tokens["accent"] in layer
        assert tokens["surface"] in layer or "rgba(" in layer
        lowered = layer.lower()
        assert "color: #fff" not in lowered
        assert "color: #ffffff" not in lowered
        assert "background: #000" not in lowered


def test_workbench_layer_keeps_pill_radius_for_status_chips() -> None:
    layer = workbench_qss("dark", dict(with_accent(DARK, "")))
    assert "border-radius: 9999px" in layer


def test_compact_density_tightens_workbench_padding() -> None:
    tokens = dict(with_accent(DARK, ""))
    comfortable = workbench_qss("dark", tokens)
    compact = workbench_qss("dark", tokens, "compact")
    assert "padding: 6px 10px" in comfortable
    assert "padding: 4px 8px" in compact
    assert "padding: 6px 14px" in comfortable
    assert "padding: 4px 10px" in compact
    assert "padding: 4px 8px" in build_qss("dark", density="compact")


def test_bottom_panel_tab_group_uses_the_pill_language() -> None:
    sheet = build_qss("dark", glass=True)
    assert "QTabWidget#kali-bottom-tabs::pane" in sheet
    assert "QTabWidget#kali-bottom-tabs QTabBar::tab:selected" in sheet


def test_chat_cards_use_the_shared_glass_card_tokens() -> None:
    sheet = build_qss("dark", glass=True)
    assert "#kali-tool-card-3d, #kali-code-block-3d" in sheet
    assert "#kali-chip-3d" in sheet
