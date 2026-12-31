import re

from aura.core.config import AppConfig
from aura.ui.theme.tokens import (
    BREAKPOINTS,
    CURSOR,
    CYBER,
    DARK,
    LIGHT,
    MOTION_MS,
    PANEL,
    RADIUS,
    SPACE,
    THEMES,
    TYPE_PT,
    build_qss,
    resolve_theme,
    theme_contract,
    tokens_for,
)


def test_default_theme_is_kali() -> None:
    assert AppConfig().theme == "kali"


def test_resolve_theme_names() -> None:
    assert resolve_theme("dark") == "dark"
    assert resolve_theme("light") == "light"
    # Unknown values fall back to dark instead of failing.
    assert resolve_theme("nonsense") == "dark"
    assert resolve_theme("system") in ("dark", "light")
    assert resolve_theme("cursor") == "cursor"


def test_stylesheets_differ_and_use_tokens() -> None:
    dark_qss = build_qss("dark")
    light_qss = build_qss("light")
    assert dark_qss != light_qss
    assert DARK["bg"] in dark_qss
    assert LIGHT["bg"] in light_qss
    assert DARK["syntax"]["Keyword"] != LIGHT["syntax"]["Keyword"]


def test_tokens_for_unknown_theme_is_dark() -> None:
    assert tokens_for("missing") is DARK


def test_design_palette_contract() -> None:
    """The clean lightweight palette must stay stable."""
    assert DARK["bg"] == "#121316"
    assert DARK["sidebar"] == "#15161a"
    assert DARK["panel"] == "#17181c"
    assert DARK["surface_alt"] == "#1f2026"
    assert DARK["surface_hover"] == "#26272e"
    assert DARK["accent"] == "#6c94f5"
    assert DARK["accent_soft"] == "#8aabf9"
    assert DARK["success"] == "#36a37a"
    assert DARK["warning"] == "#d8a54a"
    assert DARK["error"] == "#df556b"
    assert DARK["text"] == "#e8e9ee"
    assert DARK["text_muted"] == "#989aa3"
    assert DARK["text_faint"] == "#82848e"
    assert DARK["border"] == "#26272d"
    # Light theme mirrors every required key with a different value.
    for key in ("bg", "sidebar", "panel", "text", "border", "accent"):
        assert key in LIGHT
        assert LIGHT[key] != DARK[key]


def test_bevel_depth_tokens_match_web_depth_system() -> None:
    """Bevel elevation tokens stay subtle for the flat near-black chrome."""
    assert DARK["bevel_top"] == "rgba(255, 255, 255, 0.03)"
    assert DARK["bevel_bottom"] == "rgba(0, 0, 0, 0.20)"
    assert LIGHT["bevel_top"] == "rgba(255, 255, 255, 0.90)"
    assert LIGHT["bevel_bottom"] == "rgba(15, 23, 42, 0.05)"


def test_theme_uses_shared_scales() -> None:
    contract = theme_contract()
    assert contract["radius"]["md"] == RADIUS["md"]
    assert contract["space"]["md"] == SPACE["md"]
    assert contract["motion"]["normal"] == MOTION_MS["normal"]
    assert contract["panel"]["rail"] == PANEL["rail"]
    assert BREAKPOINTS["tablet"] == 900
    assert "breakpoints" in contract and "typography" in contract


def test_cursor_theme_contract() -> None:
    """The Cursor IDE palette: near-black, off-white, one blue AI accent."""
    assert "cursor" in THEMES
    assert tokens_for("cursor") is CURSOR
    assert CURSOR["bg"] == "#0f1013"
    assert CURSOR["text"] == "#eaeaea"
    assert CURSOR["accent"] == "#6c94f5"
    assert CURSOR["success"] == "#2a9a76"
    assert CURSOR["error"] == "#dc526a"
    # Flat elevation with a tighter bevel than the dark theme.
    assert CURSOR["bevel_top"] == "rgba(255, 255, 255, 0.02)"
    assert CURSOR["bevel_top"] != DARK["bevel_top"]
    qss = build_qss("cursor")
    assert CURSOR["bg"] in qss
    assert CURSOR["accent"] in qss
    # Cursor radii are tighter than the default (r_md=6 vs 8, r_lg=8 vs 10).
    assert "border-radius: 6px" in qss


def test_clean_lightweight_layer_applies_to_every_theme() -> None:
    for name in ("dark", "light", "cursor", "cyber"):
        qss = build_qss(name)
        assert "Clean Lightweight" in qss
        tokens = tokens_for(name)
        # Flat cards: hairline subtles replace raised bevels.
        assert f"border-top-color: {tokens['border_subtle']}" in qss
        # Inputs are filled at rest and accent-ringed only on focus.
        assert "QLineEdit:focus, QComboBox:focus" in qss


def test_active_palette_registry_tracks_app_theme() -> None:
    from aura.ui.theme.tokens import active_tokens, muted_color, set_active_palette

    try:
        set_active_palette(LIGHT)
        assert active_tokens() is LIGHT
        assert muted_color() == LIGHT["text_muted"]
    finally:
        set_active_palette(None)
    assert active_tokens() is DARK


def test_chat_card_tones_follow_active_palette() -> None:
    from aura.ui.widgets.chat_cards import _tone, set_active_tokens

    try:
        set_active_tokens(LIGHT)
        assert _tone("error") == LIGHT["error"]
        assert _tone("success") == LIGHT["success"]
    finally:
        set_active_tokens(None)
    assert _tone("accent") == DARK["accent"]

def _contrast(fg: str, bg: str) -> float:
    def lum(hex_color: str) -> float:
        value = hex_color.lstrip("#")
        channels = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]

        def linear(channel: float) -> float:
            return channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4

        r, g, b = (linear(channel) for channel in channels)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    light, dark = lum(fg), lum(bg)
    return (max(light, dark) + 0.05) / (min(light, dark) + 0.05)


def test_primary_text_roles_meet_wcag_aa() -> None:
    for name, palette in (("dark", DARK), ("light", LIGHT), ("cursor", CURSOR), ("cyber", CYBER)):
        for role in ("text", "text_muted", "text_faint"):
            ratio = _contrast(palette[role], palette["bg"])
            assert ratio >= 4.5, f"{name}.{role} contrast is {ratio:.2f}:1"


def test_type_scale_is_six_roles() -> None:
    assert set(theme_contract()["typography"]) == {
        "display",
        "heading",
        "title",
        "body",
        "label",
        "caption",
    }

def test_generated_qss_uses_only_type_scale_roles() -> None:
    roles = set(TYPE_PT.values())
    for name in ("dark", "light", "cursor", "cyber"):
        qss = build_qss(name)
        sizes = {float(value) for value in re.findall(r"font-size:\s*([0-9.]+)pt", qss)}
        assert sizes <= roles, f"{name} uses off-scale sizes: {sorted(sizes - roles)}"
        assert TYPE_PT["caption"] in sizes
