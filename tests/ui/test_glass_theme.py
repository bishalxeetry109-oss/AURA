"""Aurora Glass design layer contract."""
from aura.core.config import AppConfig
from aura.ui.theme.chat_qss import ambient_spec
from aura.ui.theme.palettes import CURSOR, CYBER, DARK, LIGHT
from aura.ui.theme.qss.glass import glass_qss, glass_tokens
from aura.ui.theme.tokens import build_qss, tokens_for


def test_glass_layer_is_last_and_balanced_for_every_theme() -> None:
    for name in ("dark", "light", "cursor", "cyber"):
        qss = build_qss(name)
        assert "Aurora Glass" in qss
        assert qss.count("{") == qss.count("}")
        assert qss.rindex("Aurora Glass") > qss.rindex("Shared workspace page header")


def test_glass_layer_differs_between_dark_and_light() -> None:
    dark = glass_qss("dark", DARK)
    light = glass_qss("light", LIGHT)
    assert dark != light
    assert "qlineargradient" in dark and "qlineargradient" in light
    assert "rgba(255, 255, 255, 0.94)" in dark or "rgba(25, 28, 44, 0.94)" in dark
    assert "rgba(255, 255, 255, 0.97)" in light


def test_glass_palette_tokens_exist_for_every_theme() -> None:
    for palette in (DARK, LIGHT, CYBER, CURSOR):
        for key in ("glass_highlight", "glass_stroke", "glass_fill", "glass_shadow", "aurora"):
            assert key in palette
        assert len(palette["aurora"]) == 3


def test_glass_tokens_are_computed_per_theme() -> None:
    dark = glass_tokens("cursor", tokens_for("cursor"))
    light = glass_tokens("light", LIGHT)
    assert dark["specular"] != light["specular"]
    for key in ("panel_a", "glass_a", "stroke", "popover_a", "recess_hi"):
        assert key in dark and key in light


def test_ambient_spec_has_aurora_glows_and_beams() -> None:
    for theme in ("dark", "light", "cursor", "cyber"):
        spec = ambient_spec(theme)
        assert len(spec["glows"]) >= 5
        assert len(spec.get("beams", ())) >= 2
        for beam in spec["beams"]:
            assert len(beam) == 7


def test_sidebar_and_panel_position_defaults() -> None:
    cfg = AppConfig()
    assert cfg.sidebar.position == "left"
    assert cfg.sidebar.panel_position == "bottom"
    qss = build_qss("dark")
    assert 'QDockWidget#dock_explorer[side="right"]' in qss
    assert 'QDockWidget#dock_terminal[side="right"]' in qss


def test_glass_effects_toggle_falls_back_to_flat_chrome() -> None:
    cfg = AppConfig()
    assert cfg.glass_effects is True
    flat = build_qss("dark", glass=False)
    glassy = build_qss("dark", glass=True)
    assert "Aurora Glass" not in flat
    assert "Aurora Glass" in glassy
    assert "Clean Lightweight" in flat
    assert flat.count("{") == flat.count("}")


def test_ambient_rim_light_covers_every_theme() -> None:
    for theme in ("dark", "light", "cursor", "cyber", "aurora"):
        rim = ambient_spec(theme).get("rim")
        assert rim is not None and len(rim) == 3
        assert rim[0].startswith("#")


def test_accent_override_retints_the_glass_layer() -> None:
    from aura.ui.theme.palettes import ACCENT_PRESETS, with_accent
    from aura.ui.theme.palettes import DARK as DARK_PALETTE

    assert ACCENT_PRESETS["default"][0] == ""
    custom = with_accent(DARK_PALETTE, "#22d3ee")
    assert custom["accent"] == "#22d3ee"
    assert custom["accent_soft"] != DARK_PALETTE["accent_soft"]
    assert custom["accent_strong"] != DARK_PALETTE["accent_strong"]
    assert with_accent(DARK_PALETTE, "") is DARK_PALETTE
    qss = build_qss("aurora", accent="#22d3ee")
    assert "#22d3ee" in qss
    assert qss.count("{") == qss.count("}")
