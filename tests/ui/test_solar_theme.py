"""Coverage for the Solar theme (warm daylight — amber accent)."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.chat_qss import ambient_spec
from aura.ui.theme.materials import DEPTH_MATERIALS, material_for, motion_material_for
from aura.ui.theme.palettes import LIGHT_THEMES, PALETTES, SOLAR, THEMES
from aura.ui.theme.tokens import build_qss, resolve_theme, tokens_for
from aura.ui.widgets.theme_picker import _SWATCHES


def test_solar_theme_is_registered_everywhere() -> None:
    assert "solar" in THEMES
    assert PALETTES["solar"] is SOLAR
    assert resolve_theme("solar") == "solar"
    assert tokens_for("solar")["accent"] == SOLAR["accent"]
    assert "solar" in DEPTH_MATERIALS
    assert material_for("solar").lattice_color == "#b98a4a"
    assert motion_material_for("solar")["motion_scale"] == 0.92
    assert ambient_spec("solar")["aurora"] == SOLAR["aurora"]
    assert "solar" in {key for key, _label in _SWATCHES}
    assert "solar" in LIGHT_THEMES


def test_solar_uses_the_light_glass_grammar() -> None:
    qss = build_qss("solar")
    assert qss.count("{") == qss.count("}")
    assert SOLAR["bg"] in qss
    assert SOLAR["accent"] in qss
    # Light surfaces get frosted white glass, not the dark translucent white.
    assert "rgba(255, 255, 255, 0.82)" in qss


def test_solar_palette_meets_wcag_aa_for_body_text() -> None:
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

    assert contrast(SOLAR["text"], SOLAR["bg"]) >= 4.5
    assert contrast(SOLAR["text_muted"], SOLAR["surface"]) >= 4.5
