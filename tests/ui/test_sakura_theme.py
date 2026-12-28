"""Coverage for the Sakura theme (blush daylight — rose accent)."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.chat_qss import ambient_spec
from aura.ui.theme.materials import DEPTH_MATERIALS, material_for, motion_material_for, volumetric_for
from aura.ui.theme.palettes import LIGHT_THEMES, PALETTES, SAKURA, THEMES
from aura.ui.theme.tokens import build_qss, resolve_theme, tokens_for
from aura.ui.widgets.theme_picker import _SWATCHES


def test_sakura_theme_is_registered_everywhere() -> None:
    assert "sakura" in THEMES
    assert "sakura" in LIGHT_THEMES
    assert PALETTES["sakura"] is SAKURA
    assert resolve_theme("sakura") == "sakura"
    assert tokens_for("sakura")["accent"] == SAKURA["accent"]
    assert "sakura" in DEPTH_MATERIALS
    assert material_for("sakura").lattice_color == "#d98aa4"
    assert motion_material_for("sakura")["motion_scale"] == 0.93
    assert volumetric_for("sakura")["pane_count"] >= 1
    assert ambient_spec("sakura")["aurora"] == SAKURA["aurora"]
    assert "sakura" in {key for key, _label in _SWATCHES}


def test_sakura_qss_is_balanced_and_tokenful() -> None:
    qss = build_qss("sakura")
    assert qss.count("{") == qss.count("}")
    assert SAKURA["bg"] in qss
    assert SAKURA["accent"] in qss


def test_sakura_palette_meets_wcag_aa_for_body_text() -> None:
    def luminance(hex_color: str) -> float:
        value = hex_color.lstrip("#")
        channels = [int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        linear = [
            c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    def contrast(a: str, b: str) -> float:
        high, low = sorted((luminance(a), luminance(b)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    assert contrast(SAKURA["text"], SAKURA["bg"]) >= 4.5
    assert contrast(SAKURA["text_muted"], SAKURA["surface"]) >= 4.5
    assert contrast(SAKURA["accent"], SAKURA["bg"]) >= 4.5


def test_sakura_counts_as_light_for_the_room() -> None:
    from aura.ui.widgets.art_assets import room_art_name, theme_is_light
    from aura.ui.widgets.volumetric_stage import _theme_is_light

    assert theme_is_light("sakura") is True
    assert _theme_is_light("sakura") is True
    assert room_art_name("sakura") == "aurora-room-sakura.jpg"
