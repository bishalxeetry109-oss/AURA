from aura.core.config import AppConfig
from aura.ui.theme.tokens import (
    BREAKPOINTS,
    CURSOR,
    DARK,
    LIGHT,
    MOTION_MS,
    PANEL,
    RADIUS,
    SPACE,
    THEMES,
    build_qss,
    resolve_theme,
    theme_contract,
    tokens_for,
)


def test_default_theme_is_cursor() -> None:
    assert AppConfig().theme == "cursor"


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
    """The default near-black palette (Cursor-inspired) must stay stable."""
    assert DARK["bg"] == "#0f1115"
    assert DARK["sidebar"] == "#13151b"
    assert DARK["panel"] == "#181a1f"
    assert DARK["surface_alt"] == "#1f222a"
    assert DARK["surface_hover"] == "#242731"
    assert DARK["accent"] == "#3b82f6"
    assert DARK["accent_soft"] == "#5b9bf7"
    assert DARK["success"] == "#1f8a65"
    assert DARK["warning"] == "#d9a441"
    assert DARK["error"] == "#cf2d56"
    assert DARK["text"] == "#e9ebf1"
    assert DARK["text_muted"] == "#8b8e96"
    assert DARK["text_faint"] == "#5c5f66"
    assert DARK["border"] == "#2a2d33"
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
    assert CURSOR["bg"] == "#0e1014"
    assert CURSOR["text"] == "#ececec"
    assert CURSOR["accent"] == "#3b82f6"
    assert CURSOR["success"] == "#1f8a65"
    assert CURSOR["error"] == "#cf2d56"
    # Flat elevation with a tighter bevel than the dark theme.
    assert CURSOR["bevel_top"] == "rgba(255, 255, 255, 0.02)"
    assert CURSOR["bevel_top"] != DARK["bevel_top"]
    qss = build_qss("cursor")
    assert CURSOR["bg"] in qss
    assert CURSOR["accent"] in qss
    # Cursor radii are tighter than the default (r_md=6 vs 8, r_lg=8 vs 10).
    assert "border-radius: 6px" in qss
