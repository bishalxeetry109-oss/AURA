from aura.core.config import AppConfig
from aura.ui.theme.tokens import (
    BREAKPOINTS,
    DARK,
    LIGHT,
    MOTION_MS,
    PANEL,
    RADIUS,
    SPACE,
    build_qss,
    resolve_theme,
    theme_contract,
    tokens_for,
)


def test_default_theme_is_dark() -> None:
    assert AppConfig().theme == "dark"


def test_resolve_theme_names() -> None:
    assert resolve_theme("dark") == "dark"
    assert resolve_theme("light") == "light"
    # Unknown values fall back to dark instead of failing.
    assert resolve_theme("nonsense") == "dark"
    assert resolve_theme("system") in ("dark", "light")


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
    """The blue-slate web palette (client/src/index.css) must stay stable."""
    assert DARK["bg"] == "#080a0f"
    assert DARK["sidebar"] == "#0c0f16"
    assert DARK["panel"] == "#10141d"
    assert DARK["surface_alt"] == "#151b27"
    assert DARK["surface_hover"] == "#1b2332"
    assert DARK["accent"] == "#3478f6"
    assert DARK["accent_soft"] == "#5798ff"
    assert DARK["success"] == "#27c978"
    assert DARK["warning"] == "#f4b544"
    assert DARK["error"] == "#f06464"
    assert DARK["text"] == "#f4f6fa"
    assert DARK["text_muted"] == "#a3adbd"
    assert DARK["text_faint"] == "#687487"
    assert DARK["border"] == "#252d3b"
    # Light theme mirrors every required key with a different value.
    for key in ("bg", "sidebar", "panel", "text", "border", "accent"):
        assert key in LIGHT
        assert LIGHT[key] != DARK[key]


def test_bevel_depth_tokens_match_web_depth_system() -> None:
    """Bevel elevation tokens mirror the web depth system (index.css)."""
    assert DARK["bevel_top"] == "rgba(255, 255, 255, 0.08)"
    assert DARK["bevel_bottom"] == "rgba(0, 0, 0, 0.40)"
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
