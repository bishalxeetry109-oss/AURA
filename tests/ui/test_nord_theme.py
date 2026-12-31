"""Coverage for the Nord theme (arctic slate — frost accent)."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.chat_qss import ambient_spec
from aura.ui.theme.materials import DEPTH_MATERIALS, material_for, motion_material_for
from aura.ui.theme.palettes import NORD, PALETTES, THEMES
from aura.ui.theme.tokens import build_qss, resolve_theme, tokens_for
from aura.ui.widgets.theme_picker import _SWATCHES


def test_nord_theme_is_registered_everywhere() -> None:
    assert "nord" in THEMES
    assert PALETTES["nord"] is NORD
    assert resolve_theme("nord") == "nord"
    assert tokens_for("nord")["accent"] == NORD["accent"]
    assert "nord" in DEPTH_MATERIALS
    assert material_for("nord").lattice_color == NORD["accent"]
    assert motion_material_for("nord")["motion_scale"] == 0.92
    assert ambient_spec("nord")["aurora"] == NORD["aurora"]
    assert "nord" in {key for key, _label in _SWATCHES}


def test_nord_qss_is_balanced_and_tokenful() -> None:
    qss = build_qss("nord")
    assert qss.count("{") == qss.count("}")
    assert NORD["bg"] in qss
    assert NORD["accent"] in qss


def test_nord_palette_meets_wcag_aa_for_body_text() -> None:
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

    assert contrast(NORD["text"], NORD["bg"]) >= 4.5
    assert contrast(NORD["text_muted"], NORD["surface"]) >= 4.5
